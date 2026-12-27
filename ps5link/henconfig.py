"""Read and save etaHEN and OnionHEN settings over FTP.

Paths and formats:

  etaHEN    /data/etaHEN/config.ini
            Simple INI, usually one [Settings] section with lines like
            "FTP = 1" (0/1 switches). Keys are matched by name, in any section.

  OnionHEN  /data/OnionHEN/config.ini
            (also /data/onionHEN/config.ini and /user/data/OnionHEN/config.ini)
            Standard INI with [section] headers and "key=value" lines:
            [toolbox] language=system. Rows use "section.key" names.

Save changes only the lines of the keys that changed. Comments, blank lines,
line order and the line ending style stay as they are. The old file is kept in
data/backups/henconfig first, and the file is read back and compared after the
write; on a mismatch the old text is put back.
"""

import os
import re
import time

from . import ftpclient, settings

CONFIG_MAX_BYTES = 256 * 1024
BACKUP_FOLDER = "henconfig"

HENS = {
    "etahen": {
        "id": "etahen",
        "label": "etaHEN",
        "paths": ("/data/etaHEN/config.ini",),
        "folders": (
            ("/data/etaHEN/plugins", "Plugins", False),
            ("/data/etaHEN/game_plugins", "Game plugins", True),
        ),
    },
    "onionhen": {
        "id": "onionhen",
        "label": "OnionHEN",
        "paths": (
            "/data/OnionHEN/config.ini",
            "/data/onionHEN/config.ini",
            "/user/data/OnionHEN/config.ini",
        ),
        "folders": (
            ("/data/OnionHEN/plugins", "Plugins", False),
            ("/user/data/OnionHEN/plugins", "Plugins (user data)", False),
        ),
    },
}
HEN_IDS = tuple(HENS)

ONIONHEN_LANGUAGES = (
    "system", "en", "de", "fr", "es", "it", "ja", "ko", "zh-Hans", "zh-Hant",
    "pl", "ru", "pt-BR", "pt-PT", "ar", "th", "nl", "fi", "sv", "da", "no",
    "tr", "cs", "hu", "el", "ro", "vi", "id", "uk",
)

# Advanced keys from the etaHEN README and config parser.
_ETAHEN_SPECS = {
    "ps5debug": ("Auto-load PS5Debug", "bool", None),
    "ftp": ("FTP server (port 1337)", "bool", None),
    "discord_rpc": ("Discord RPC server (port 8000)", "bool", None),
    "toolbox_auto_start": ("Start the Toolbox at boot", "bool", None),
    "allow_data_in_sandbox": ("Allow /data in app sandbox", "bool", None),
    "dpi": ("Direct PKG Installer (port 9090)", "bool", None),
    "dpi_v2": ("Direct PKG Installer v2 (port 12800)", "bool", None),
    "klog": ("Kernel log server (port 9081)", "bool", None),
    "allow_ftp_dev_access": ("FTP developer access", "bool", None),
    "startoption": (
        "Open at start", "choice",
        (("0", "None"), ("1", "Home menu"), ("2", "Settings"), ("3", "Toolbox"), ("4", "Itemzflow")),
    ),
    "rest_mode_delay_seconds": ("Rest mode delay (seconds)", "number", (0, 300)),
    "util_rest_kill": ("Kill the util daemon in rest mode", "bool", None),
    "game_rest_kill": ("Close the game in rest mode", "bool", None),
    "libhijacker_cheats": ("Cheats support", "bool", None),
    "kstuff_shortcut_opt": ("kstuff toggle on the Create button", "bool", None),
    "cheats_shortcut_opt": ("Cheats menu shortcut", "bool", None),
    "toolbox_shortcut_opt": ("Toolbox shortcut", "bool", None),
    "games_shortcut_opt": ("Games menu shortcut", "bool", None),
    "litemode": ("Lite mode", "bool", None),
    "legacy_cmd_server": ("Legacy command server", "bool", None),
    "disable_toolbox_auto_start_for_rest_mode": ("Skip Toolbox start after rest mode", "bool", None),
    "app_jb_debug_msg": ("App jailbreak debug messages", "bool", None),
    "auto_eject_disc": ("Eject the disc automatically", "bool", None),
    "display_tids": ("Show Title IDs", "bool", None),
    "enable_fan_speed": ("Fan speed control", "bool", None),
}

# Keys from the OnionHEN Configuration.md file.
_ONIONHEN_SPECS = {
    "meta.schema_version": ("Config schema version", "text", None),
    "toolbox.language": ("Toolbox language", "choice", tuple((item, item) for item in ONIONHEN_LANGUAGES)),
    "startup.open_after_load": (
        "Page after load", "choice",
        (("none", "Stay on the current page"), ("home_menu", "Home menu")),
    ),
    "startup.show_thanks": ("Show thanks message at start", "bool", None),
    "logging.level": (
        "Log level", "choice",
        (("off", "Off"), ("error", "Error"), ("warn", "Warn"), ("info", "Info"), ("debug", "Debug"), ("trace", "Trace")),
    ),
    "logging.max_bytes": ("Max log file size (for example 2m)", "text", None),
    "pkg.search_paths": ("PKG scan folders", "text", None),
    "pkg.quick_paths": ("PKG shortcut folders", "text", None),
    "home_screen.show_title_ids": ("Show Title IDs on the home screen", "bool", None),
    "game_menu.show_onionhen_options": ("Show OnionHEN in the game options menu", "bool", None),
    "display.unlock_hfr_vrr": ("Unlock HFR/VRR", "bool", None),
    "display.force_120hz": ("Force 120Hz", "bool", None),
    "rest_mode.resume_reinject_delay_seconds": ("Rest mode delay (seconds)", "number", (0, 255)),
    "cheats.mirror": (
        "Cheat download mirror", "choice",
        (("auto", "Auto"), ("github", "GitHub"), ("cnb", "cnb.cool")),
    ),
    "app_jailbreak.enabled": ("App jailbreak", "bool", None),
    "app_jailbreak.debug_notifications": ("App jailbreak notifications", "bool", None),
    "app_jailbreak.exact_title_ids": ("Allowed Title IDs", "text", None),
    "app_jailbreak.title_id_prefixes": ("Allowed Title ID prefixes", "text", None),
    "cooling.fan_control": (
        "Fan control", "choice",
        (("automatic", "Automatic"), ("temperature_threshold", "Temperature threshold")),
    ),
    "cooling.temperature_threshold_celsius": ("Fan temperature threshold (C)", "number", (0, 100)),
    "overlay.enabled": ("Show the monitor bar", "bool", None),
    "overlay.background": ("Monitor bar background", "bool", None),
    "overlay.edge": (
        "Monitor bar edge", "choice",
        (("top", "Top"), ("bottom", "Bottom")),
    ),
    "overlay.align": (
        "Monitor bar alignment", "choice",
        (("left", "Left"), ("center", "Center"), ("right", "Right")),
    ),
    "overlay.font_size": (
        "Monitor bar text size", "choice",
        (("small", "Small"), ("medium", "Medium"), ("large", "Large")),
    ),
    "overlay.cpu_usage_mode": (
        "CPU usage mode", "choice",
        (("average", "Average"), ("per_core", "Per core")),
    ),
    "overlay.order": ("Monitor bar order", "text", None),
    "overlay.show_fps": ("Show FPS", "bool", None),
    "overlay.show_cpu": ("Show CPU", "bool", None),
    "overlay.show_gpu": ("Show GPU", "bool", None),
    "overlay.show_memory": ("Show memory", "bool", None),
    "overlay.show_ip_address": ("Show IP address", "bool", None),
    "overlay.show_fan_duty": ("Show fan duty", "bool", None),
    "shortcuts.cheats_menu": ("Cheats menu shortcut", "text", None),
    "shortcuts.toolbox": ("Toolbox shortcut", "text", None),
    "shortcuts.game_monitor": ("Game monitor shortcut", "text", None),
}

_SECTION_RE = re.compile(r"^\s*\[([^\[\]]+)\]\s*$")
_KV_RE = re.compile(r"^(\s*)([A-Za-z0-9_.\-]+)(\s*=\s*)(.*?)(\s*)$")
_INT_RE = re.compile(r"^-?\d+$")
_TRUE = ("true", "1", "on", "yes")
_FALSE = ("false", "0", "off", "no")


class HenConfigError(Exception):
    pass


# -- helpers -----------------------------------------------------------------

def _hen(hen_id):
    key = str(hen_id or "").strip().lower()
    if key not in HENS:
        raise HenConfigError("Unknown HEN: %s. Use etahen or onionhen." % str(hen_id)[:30])
    return HENS[key]


def _newline_of(text):
    return "\r\n" if "\r\n" in text else "\n"


def _parse_bool(raw):
    """Return True, False or None for a switch value."""
    low = str(raw or "").strip().lower()
    if low in _TRUE:
        return True
    if low in _FALSE:
        return False
    return None


def _falseish(raw):
    low = str(raw or "").strip().lower()
    return low in _FALSE


# -- parsing -----------------------------------------------------------------

def _entries(hen, text):
    """Return one entry per key=value line: line number, section, key, raw, id."""
    out = []
    seen = set()
    section = ""
    is_eta = hen["id"] == "etahen"
    for idx, raw in enumerate(str(text or "").splitlines()):
        stripped = raw.strip()
        if not stripped or stripped[0] in ";#":
            continue
        sec_match = _SECTION_RE.match(raw)
        if sec_match:
            section = sec_match.group(1).strip()
            continue
        match = _KV_RE.match(raw)
        if not match:
            continue
        key_text = match.group(2)
        raw_value = match.group(4).strip()
        shown_section = section
        shown_key = key_text
        if is_eta:
            if "." in key_text:
                head, _dot, tail = key_text.rpartition(".")
                if head:
                    shown_section = head
                    shown_key = tail
            ident = shown_key.casefold()
        else:
            if section:
                ident = (section.casefold() + "." + key_text.casefold())
            elif "." in key_text:
                head, _dot, tail = key_text.rpartition(".")
                shown_section = head
                shown_key = tail
                ident = key_text.casefold()
            else:
                continue  # a bare OnionHEN key with no section is not a setting
        if ident in seen:
            continue
        seen.add(ident)
        out.append({
            "line": idx,
            "section": shown_section,
            "key": shown_key,
            "raw": raw_value,
            "id": ident,
        })
    return out


def _normalize_value(hen, kind, value_list, raw):
    """Return the display value for a row, or None when it does not fit the kind."""
    if kind == "bool":
        flag = _parse_bool(raw)
        if flag is None:
            return None
        return "true" if flag else "false"
    if kind == "number":
        text = str(raw or "").strip()
        if not _INT_RE.match(text):
            return None
        return str(int(text))
    if kind == "choice":
        values = [item[0] for item in value_list or ()]
        text = str(raw or "").strip()
        if text in values:
            return text
        for item in values:
            if item.casefold() == text.casefold():
                return item
        return None
    return str(raw or "").strip()


def _infer_kind(hen, raw):
    text = str(raw or "").strip()
    if hen["id"] == "etahen":
        if text in ("0", "1"):
            return "bool"
        if _INT_RE.match(text):
            return "number"
        return "text"
    low = text.lower()
    if low in ("true", "false"):
        return "bool"
    if _INT_RE.match(text):
        return "number"
    return "text"


def _rows(hen, text):
    """Return (rows, entries, by_id). The row order is the file order."""
    rows = []
    entries = _entries(hen, text)
    by_id = {}
    specs = _ETAHEN_SPECS if hen["id"] == "etahen" else _ONIONHEN_SPECS
    for entry in entries:
        ident = entry["id"]
        spec = specs.get(ident)
        kind = ""
        label = ""
        choices = None
        minimum = None
        maximum = None
        if spec:
            label, kind, extra = spec
            if kind == "choice":
                choices = tuple(extra or ())
            elif kind == "number":
                minimum, maximum = extra if extra else (None, None)
        known = spec is not None
        if not kind:
            kind = _infer_kind(hen, entry["raw"])
        raw = entry["raw"]
        if kind == "text":
            normalized = raw
        else:
            normalized = _normalize_value(hen, kind, choices, raw)
            if normalized is None:
                # A key whose value does not fit its kind: let the user edit it as text.
                kind = "text"
                choices = None
                minimum = None
                maximum = None
                normalized = raw
        key_name = ident if hen["id"] == "onionhen" else entry["key"]
        row = {
            "key": key_name,
            "section": entry["section"],
            "label": label or entry["key"],
            "value": normalized,
            "original": normalized,
            "kind": kind,
            "choices": [{"value": item[0], "label": item[1]} for item in (choices or ())],
            "min": minimum,
            "max": maximum,
            "known": known,
        }
        rows.append(row)
        by_id[ident] = row
    return rows, entries, by_id


def parse_rows(hen_id, text):
    """Parse config text and return the setting rows for a HEN id."""
    hen = _hen(hen_id)
    rows, _entries_list, _by_id = _rows(hen, text)
    return rows


# -- coercion and line edit ---------------------------------------------------

def _coerce_for_save(hen, row, value):
    """Return (write text, normalized value) for one change."""
    label = row["label"]
    kind = row["kind"]
    if kind == "bool":
        if isinstance(value, bool):
            flag = value
        elif isinstance(value, int) and value in (0, 1):
            flag = bool(value)
        else:
            flag = _parse_bool(value)
            if flag is None:
                raise HenConfigError("%s must be true or false." % label)
        normalized = "true" if flag else "false"
        write = ("1" if flag else "0") if hen["id"] == "etahen" else normalized
        return write, normalized
    if kind == "number":
        if isinstance(value, bool):
            raise HenConfigError("%s must be a whole number." % label)
        text = str(value).strip()
        if not _INT_RE.match(text):
            raise HenConfigError("%s must be a whole number." % label)
        number = int(text)
        minimum, maximum = row.get("min"), row.get("max")
        if minimum is not None and number < minimum:
            raise HenConfigError("%s must be between %d and %d." % (label, minimum, maximum))
        if maximum is not None and number > maximum:
            raise HenConfigError("%s must be between %d and %d." % (label, minimum, maximum))
        text = str(number)
        return text, text
    if kind == "choice":
        values = [item["value"] for item in row.get("choices") or ()]
        text = str(value).strip()
        if text not in values:
            for item in values:
                if item.casefold() == text.casefold():
                    text = item
                    break
            else:
                raise HenConfigError("%s must be one of: %s." % (label, ", ".join(values[:8])))
        return text, text
    if isinstance(value, (dict, list, tuple)) or value is None:
        raise HenConfigError("%s must be text." % label)
    text = str(value).replace("\r", " ").replace("\n", " ").strip()
    if "\x00" in text or len(text) > 300:
        raise HenConfigError("%s is not valid (keep it on one line, 300 characters or fewer)." % label)
    return text, text


def _key_id(hen, raw_key):
    key = str(raw_key or "").strip()
    if not key:
        raise HenConfigError("A setting name is missing.")
    if hen["id"] == "etahen":
        ident = key.rpartition(".")[2] if "." in key else key
        return ident.casefold()
    if "." not in key:
        raise HenConfigError("Use section.key for OnionHEN settings, like toolbox.language.")
    return key.casefold()


def _apply(hen, text, changes, by_id):
    """Return the new text with only the changed lines rewritten."""
    source = str(text or "")
    newline = _newline_of(source)
    lines = source.splitlines()
    trailing = source.endswith(("\n", "\r"))
    id_to_line = {}
    for entry in _entries(hen, source):
        id_to_line[entry["id"]] = entry["line"]
    for ident, value_text in changes.items():
        row = by_id[ident]
        idx = id_to_line.get(ident)
        if idx is None or idx >= len(lines):
            raise HenConfigError("%s could not be changed in the file." % row["label"])
        match = _KV_RE.match(lines[idx])
        if not match:
            raise HenConfigError("%s could not be changed in the file." % row["label"])
        lines[idx] = match.group(1) + match.group(2) + match.group(3) + str(value_text) + match.group(5)
    joined = newline.join(lines)
    if trailing:
        joined += newline
    return joined


# -- FTP helpers --------------------------------------------------------------

def _read_config(client, hen):
    for path in hen["paths"]:
        text = client.read_text(path, missing_ok=True, limit=CONFIG_MAX_BYTES)
        if text is not None:
            return path, text
    raise HenConfigError(
        "%s config.ini was not found on the PS5 (%s). Check that %s is loaded and the FTP server is on."
        % (hen["label"], hen["paths"][0], hen["label"])
    )


def _backup(hen_id, text):
    settings.ensure_dirs()
    folder = os.path.join(settings.BACKUP_DIR, BACKUP_FOLDER)
    os.makedirs(folder, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = "%s-%s-config.ini" % (stamp, hen_id)
    path = os.path.join(folder, name)
    bump = 1
    while os.path.exists(path):
        bump += 1
        path = os.path.join(folder, "%s-%d-%s-config.ini" % (stamp, bump, hen_id))
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    return path


# -- public API ---------------------------------------------------------------

def read(cfg, hen_id):
    """Read one HEN's config.ini over FTP and return its setting rows."""
    hen = _hen(hen_id)
    try:
        with ftpclient.PS5FTP(cfg, timeout=8) as client:
            path, text = _read_config(client, hen)
    except ftpclient.FTPError as exc:
        raise HenConfigError(str(exc)) from exc
    rows, _entries_list, _by_id = _rows(hen, text)
    return {
        "ok": True,
        "hen": hen["id"],
        "label": hen["label"],
        "path": path,
        "rows": rows,
        "changed": False,
    }


def save(cfg, hen_id, changes):
    """Save changed settings to one HEN's config.ini and verify the read-back."""
    hen = _hen(hen_id)
    if not isinstance(changes, dict):
        raise HenConfigError("The %s settings are not valid." % hen["label"])
    if len(changes) > 200:
        raise HenConfigError("Too many %s settings were sent." % hen["label"])
    try:
        with ftpclient.PS5FTP(cfg, timeout=8) as client:
            path, text = _read_config(client, hen)
            _rows_before, _entries_list, by_id = _rows(hen, text)
            clean = {}
            for raw_key, raw_value in changes.items():
                ident = _key_id(hen, raw_key)
                row = by_id.get(ident)
                if row is None:
                    raise HenConfigError("%s has no setting named %s." % (hen["label"], str(raw_key)[:60]))
                write_text, normalized = _coerce_for_save(hen, row, raw_value)
                if normalized == row["value"]:
                    continue
                clean[ident] = write_text
            if not clean:
                return {
                    "ok": True,
                    "hen": hen["id"],
                    "label": hen["label"],
                    "path": path,
                    "rows": _rows(hen, text)[0],
                    "saved": 0,
                    "changed": False,
                    "backup": "",
                    "message": "No %s setting changes to save." % hen["label"],
                }
            new_text = _apply(hen, text, clean, by_id)
            backup = _backup(hen["id"], text)
            client.write_text(path, new_text)
            back = client.read_text(path, missing_ok=True, limit=CONFIG_MAX_BYTES)
            if back != new_text:
                try:
                    client.write_text(path, text)
                except ftpclient.FTPError:
                    pass
                raise HenConfigError(
                    "The %s settings read back from the PS5 do not match. The old file was put back."
                    % hen["label"]
                )
    except ftpclient.FTPError as exc:
        raise HenConfigError(str(exc)) from exc
    count = len(clean)
    message = "Saved %d setting%s to %s. Restart the PS5 or reload %s to apply them." % (
        count, "" if count == 1 else "s", path, hen["label"],
    )
    message += " The old file is kept at data/backups/%s/%s." % (BACKUP_FOLDER, os.path.basename(backup))
    return {
        "ok": True,
        "hen": hen["id"],
        "label": hen["label"],
        "path": path,
        "rows": _rows(hen, new_text)[0],
        "saved": count,
        "changed": True,
        "backup": backup,
        "message": message,
    }


def _file_rows(entries, folder):
    out = []
    for item in entries or []:
        if not isinstance(item, dict) or not item.get("name") or item.get("dir"):
            continue
        size = int(item.get("size") or 0)
        out.append({
            "name": item["name"],
            "size": size,
            "folder": folder,
            "path": item.get("path") or folder.rstrip("/") + "/" + item["name"],
        })
    out.sort(key=lambda row: row["name"].lower())
    return out


def plugins(cfg, hen_id):
    """List the plugin files for one HEN over FTP. Returns all folders that exist."""
    hen = _hen(hen_id)
    folders = []
    flat = []
    try:
        with ftpclient.PS5FTP(cfg, timeout=8) as client:
            for path, label, has_games in hen["folders"]:
                try:
                    raw = client.listdir(path)
                except ftpclient.FTPError:
                    raw = None
                if raw is None:
                    if hen["id"] == "onionhen" and folders:
                        continue  # only the second OnionHEN path is missing; main one is shown
                    folders.append({
                        "path": path, "label": label, "exists": False,
                        "files": [], "subfolders": [],
                    })
                    continue
                files = _file_rows(raw, path)
                subfolders = []
                if has_games:
                    for item in raw:
                        if not isinstance(item, dict) or not item.get("dir"):
                            continue
                        sub_path = item.get("path") or path.rstrip("/") + "/" + item["name"]
                        try:
                            sub_raw = client.listdir(sub_path)
                        except ftpclient.FTPError:
                            sub_raw = []
                        sub_files = _file_rows(sub_raw, sub_path)
                        subfolders.append({"name": item["name"], "path": sub_path, "files": sub_files})
                        files.extend(sub_files)
                    files.sort(key=lambda row: (row["folder"].lower(), row["name"].lower()))
                folders.append({
                    "path": path, "label": label, "exists": True,
                    "files": files, "subfolders": subfolders,
                })
                flat.extend(files)
    except ftpclient.FTPError as exc:
        raise HenConfigError(str(exc)) from exc
    if hen["id"] == "onionhen":
        kept = [item for item in folders if item["exists"]] or folders[:1]
        folders = kept
    return {
        "ok": True,
        "hen": hen["id"],
        "label": hen["label"],
        "folders": folders,
        "files": flat,
    }
