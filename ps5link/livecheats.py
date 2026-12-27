"""Live cheats: turn a cheat on or off in a running game from this PC.

A cheat file (JSON or SHN) lists memory patches: a module (usually
eboot.bin), an offset and the bytes to write when the cheat is on (and the
old bytes to write back when it is off). ps5debug-NG on the PS5 (port 744)
gives memory read and write, so the app can write those bytes straight into
the running game instead of turning cheats on in the HEN menu on the TV.

What is kept on this PC:
  data/livecheats.json   which cheat mods are ON, per title ID and module
  data/cheats/files/...  the cheat file cache (shared with the Cheats page)

Safety:
  - a step is refused when the module base is not found (base 0) or when the
    step needs a module section (section > 0); those tables are not known here
  - every write is read back and compared; on a mismatch the old bytes are
    put back (when the file has off bytes) and the mod is not marked as ON
"""

import copy
import hashlib
import json
import os
import re
import threading
import time
import uuid
import xml.etree.ElementTree as ET

from . import cheats, settings

HEX_SEP_RE = re.compile(r"[\s\-_:]+")
XML_DECL_RE = re.compile(r"^\s*<\?xml[^>]*\?>", re.I)
TITLE_PREFIX_RE = re.compile(r"^([A-Z]{4}\d{5})")
STATE_VERSION = 1
STATE_MAX_ENTRIES = 200
STATE_MAX_BYTES = 512 * 1024


class LiveCheatsError(Exception):
    pass


# -- ps5debug-NG (imported when used so the module loads without the payload) --

def _dbg():
    from . import debugger
    return debugger


def _dbg_error(exc):
    """Turn a debugger error into a live cheats error with the same text."""
    return LiveCheatsError(str(exc) or "The debugger connection failed.")


# -- small parsing helpers ----------------------------------------------------

def _hex_bytes(value):
    """Turn 'B9-02-00-90', '90 90 90' or '0x9090' into bytes. Empty -> b''."""
    text = str(value or "").strip()
    if not text:
        return b""
    out = []
    for token in HEX_SEP_RE.split(text):
        if not token:
            continue
        if token.lower().startswith("0x"):
            token = token[2:]
        out.append(token)
    joined = "".join(out)
    if not joined:
        return b""
    if len(joined) % 2:
        raise ValueError("odd number of hex digits")
    return bytes.fromhex(joined)


def _parse_offset(value):
    """Cheat offsets are hex text, with or without 0x (GoldHEN reads them base 16)."""
    if isinstance(value, bool):
        raise ValueError("not an offset")
    if isinstance(value, int):
        return value
    text = str(value or "").strip()
    if not text:
        raise ValueError("empty offset")
    if text.lower().startswith("0x"):
        return int(text, 16)
    return int(text, 16)


def _int_or_zero(value):
    try:
        return int(str(value).strip(), 0)
    except (TypeError, ValueError):
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            return 0


def _truthy(value):
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def _decode(raw, fmt):
    """Decode a cheat file. SHN files can be UTF-8 or UTF-16."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace").lstrip("\ufeff")
    if fmt == "shn" and len(raw) > 3 and raw[1:2] == b"\x00" and raw[3:4] == b"\x00":
        try:
            return raw.decode("utf-16-le", "replace").lstrip("\ufeff")
        except UnicodeDecodeError:
            pass
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("utf-8", "replace").lstrip("\ufeff")


def _step(raw, label):
    """One memory patch from a JSON memory object or an SHN Cheatline dict."""
    if not isinstance(raw, dict):
        return None
    offset_text = raw.get("offset")
    if offset_text is None or str(offset_text).strip() == "":
        return None
    try:
        offset = _parse_offset(offset_text)
    except ValueError:
        return None
    try:
        on = _hex_bytes(raw.get("on"))
        off = _hex_bytes(raw.get("off"))
    except ValueError:
        return None
    if not on or offset < 0:
        return None
    section = _int_or_zero(raw.get("section") or 0)
    if section < 0:
        section = 0
    return {
        "label": label,
        "offset": offset,
        "on": on,
        "off": off,
        "section": section,
        "absolute": _truthy(raw.get("absolute")),
    }


# -- cheat file parsers -------------------------------------------------------

def parse_json(text):
    """Parse a GoldHEN/etaHEN JSON cheat file.

    Returns {name, process, credits, mods: [{name, description, steps: [...]}]}
    where each step is {label, offset, on: bytes, off: bytes, section, absolute}.
    """
    clean = str(text or "").lstrip("\ufeff")
    try:
        root = json.loads(clean)
    except ValueError as exc:
        raise LiveCheatsError("The JSON cheat file is not valid JSON. It may be broken in the cheat repository.") from exc
    if not isinstance(root, dict):
        raise LiveCheatsError("The JSON cheat file is not a GoldHEN cheat file.")
    mods = []
    for mod in root.get("mods") or []:
        if not isinstance(mod, dict):
            continue
        steps = []
        memory = mod.get("memory")
        if isinstance(memory, list):
            for idx, item in enumerate(memory):
                step = _step(item, idx)
                if step:
                    steps.append(step)
        mods.append({
            "name": str(mod.get("name") or "")[:200],
            "description": str(mod.get("description") or "")[:400],
            "steps": steps,
        })
    credits = []
    for item in root.get("credits") or []:
        if isinstance(item, (str, int, float)):
            credits.append(str(item)[:80])
        elif isinstance(item, dict) and item.get("name"):
            credits.append(str(item.get("name"))[:80])
    if not any(mod["steps"] for mod in mods):
        raise LiveCheatsError(
            "This JSON cheat file has no memory patches that the live cheat tool can write. "
            "Turn the cheat on in the HEN menu, or pick another cheat file."
        )
    return {
        "name": str(root.get("name") or "")[:160],
        "process": str(root.get("process") or "eboot.bin")[:80],
        "credits": credits[:12],
        "mods": mods,
    }


def parse_shn(text):
    """Parse a GoldHEN/etaHEN SHN (XML Trainer) cheat file. Same shape as parse_json."""
    clean = XML_DECL_RE.sub("", str(text or "").lstrip("\ufeff"), count=1)
    try:
        root = ET.fromstring(clean)
    except ET.ParseError as exc:
        raise LiveCheatsError("The SHN cheat file is not valid XML. It may be broken in the cheat repository.") from exc
    if str(root.tag).lower() != "trainer":
        raise LiveCheatsError("The SHN cheat file is not a trainer file.")
    mods = []
    for node in root.findall("Cheat"):
        steps = []
        for idx, line in enumerate(node.findall("Cheatline")):
            raw = {
                "offset": (line.findtext("Offset") or "").strip(),
                "on": (line.findtext("ValueOn") or "").strip(),
                "off": (line.findtext("ValueOff") or "").strip(),
                "section": (line.findtext("Section") or "0").strip(),
                "absolute": (line.findtext("Absolute") or "").strip(),
            }
            step = _step(raw, idx)
            if step:
                steps.append(step)
        mods.append({
            "name": str(node.get("Text") or "").strip()[:200],
            "description": str(node.get("Description") or "").strip()[:400],
            "steps": steps,
        })
    if not any(mod["steps"] for mod in mods):
        raise LiveCheatsError(
            "This SHN cheat file has no memory patches that the live cheat tool can write. "
            "Turn the cheat on in the HEN menu, or pick another cheat file."
        )
    moderator = str(root.get("Moder") or "").strip()
    return {
        "name": str(root.get("Game") or "")[:160],
        "process": str(root.get("Process") or "eboot.bin")[:80],
        "credits": [moderator[:80]] if moderator else [],
        "mods": mods,
    }


def parse_cheat(fmt, text, file=""):
    fmt = str(fmt or "").strip().lower()
    if fmt == "json":
        return parse_json(text)
    if fmt == "shn":
        return parse_shn(text)
    if fmt == "mc4":
        raise LiveCheatsError(
            "MC4 cheat files are encrypted, so the live cheat tool cannot read them. "
            "Pick a JSON or SHN cheat, or turn the MC4 cheat on in the HEN menu."
        )
    raise LiveCheatsError("Pick a JSON or SHN cheat file for live cheats.")


# -- load a cheat file from the library cache ---------------------------------

def load_file(source, fmt, file):
    """Return the cheat file text from the PC cache (or GitHub). Never sends to the PS5."""
    source = str(source or "").strip()
    fmt = str(fmt or "").strip().lower()
    file = str(file or "").strip()
    if fmt == "mc4":
        raise LiveCheatsError(
            "MC4 cheat files are encrypted, so the live cheat tool cannot read them. "
            "Pick a JSON or SHN cheat, or turn the MC4 cheat on in the HEN menu."
        )
    if fmt not in ("json", "shn"):
        raise LiveCheatsError("Pick a JSON or SHN cheat file for live cheats.")
    try:
        entry = cheats.find_entry(source, fmt, file)
        path = cheats.ensure_local(entry)
    except cheats.CheatsError as exc:
        raise LiveCheatsError(str(exc)) from exc
    try:
        with open(path, "rb") as handle:
            raw = handle.read(cheats.MAX_CHEAT_BYTES + 1)
    except OSError as exc:
        raise LiveCheatsError("Could not read the saved cheat file %s on this PC: %s" % (file[:80], exc)) from exc
    if not raw or len(raw) > cheats.MAX_CHEAT_BYTES:
        raise LiveCheatsError("The cheat file %s is empty or too large." % file[:80])
    text = _decode(raw, fmt)
    return {
        "ok": True,
        "source": entry["source"],
        "fmt": fmt,
        "format": fmt,
        "file": entry["file"],
        "titleId": entry.get("titleId") or "",
        "game": entry.get("game") or "",
        "version": entry.get("version") or "",
        "text": text,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "size": len(raw),
    }


# -- state file ---------------------------------------------------------------

_state_lock = threading.RLock()


def state_path():
    return os.path.join(settings.DATA_DIR, "livecheats.json")


def read_state():
    """Return {'version': 1, 'items': {key: {titleId, process, file, mods: [...]}}}."""
    with _state_lock:
        try:
            with open(state_path(), "r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except (OSError, ValueError):
            return {"version": STATE_VERSION, "items": {}}
    if not isinstance(raw, dict) or not isinstance(raw.get("items"), dict):
        return {"version": STATE_VERSION, "items": {}}
    items = {}
    for key, entry in raw["items"].items():
        if not isinstance(key, str) or not isinstance(entry, dict):
            continue
        file_meta = entry.get("file") if isinstance(entry.get("file"), dict) else {}
        mods = []
        for mod in entry.get("mods") or []:
            if not isinstance(mod, dict) or not isinstance(mod.get("index"), int) or isinstance(mod.get("index"), bool):
                continue
            if mod["index"] < 0:
                continue
            mods.append({"index": mod["index"], "name": str(mod.get("name") or "")[:200]})
        if not mods:
            continue
        items[key[:200]] = {
            "titleId": str(entry.get("titleId") or "")[:16],
            "process": str(entry.get("process") or "")[:80],
            "gameName": str(entry.get("gameName") or "")[:160],
            "file": {
                "source": str(file_meta.get("source") or "")[:40],
                "format": str(file_meta.get("format") or "")[:8],
                "file": str(file_meta.get("file") or "")[:200],
            },
            "mods": mods[:1000],
            "updated": str(entry.get("updated") or "")[:32],
        }
    return {"version": STATE_VERSION, "items": items}


def write_state(state):
    """Write the state file (atomic). Keeps at most STATE_MAX_ENTRIES entries."""
    items = state.get("items") if isinstance(state, dict) else None
    if not isinstance(items, dict):
        raise LiveCheatsError("The live cheat state is not valid.")
    clean = {"version": STATE_VERSION, "items": {}}
    entries = sorted(
        items.items(),
        key=lambda kv: str((kv[1] or {}).get("updated") or "") if isinstance(kv[1], dict) else "",
        reverse=True,
    )[:STATE_MAX_ENTRIES]
    for key, entry in entries:
        if not isinstance(entry, dict):
            continue
        mods = [m for m in (entry.get("mods") or []) if isinstance(m, dict) and isinstance(m.get("index"), int)]
        if not mods:
            continue
        clean["items"][str(key)[:200]] = copy.deepcopy(entry)
    raw = json.dumps(clean, separators=(",", ":"))
    if len(raw.encode("utf-8")) > STATE_MAX_BYTES:
        # drop the oldest half until the file fits
        keys = list(clean["items"])
        for key in keys[len(keys) // 2:]:
            clean["items"].pop(key, None)
        raw = json.dumps(clean, separators=(",", ":"))
    with _state_lock:
        os.makedirs(settings.DATA_DIR, exist_ok=True)
        path = state_path()
        tmp = path + ".%s.part" % uuid.uuid4().hex[:8]
        try:
            with open(tmp, "w", encoding="utf-8") as handle:
                handle.write(raw)
            os.replace(tmp, path)
        except OSError as exc:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise LiveCheatsError("Could not save the live cheat state on this PC: %s" % exc) from exc
    return clean


# -- game process and debugger status ----------------------------------------

def _title_of_file(file, fallback=""):
    match = TITLE_PREFIX_RE.match(str(file or "").upper())
    return match.group(1) if match else str(fallback or "").upper()


def _game_summary(process):
    if not isinstance(process, dict):
        return None
    return {
        "pid": int(process.get("pid") or 0),
        "name": str(process.get("name") or ""),
        "appId": process.get("appId"),
        "titleId": str(process.get("titleId") or "").upper(),
    }


def _pick_game(processes, title_id=""):
    rows = [p for p in (processes or []) if isinstance(p, dict)]
    title_id = str(title_id or "").strip().upper()
    if title_id:
        for proc in rows:
            if str(proc.get("titleId") or "").upper() == title_id:
                return proc
        return None
    candidates = []
    for proc in rows:
        tid = str(proc.get("titleId") or "").upper()
        name = str(proc.get("name") or "").lower()
        path = str(proc.get("path") or "").lower()
        if re.match(r"^(PPSA|CUSA)\d{5}$", tid) or "eboot" in name or "eboot" in path:
            candidates.append(proc)
    if not candidates:
        return None

    def rank(proc):
        name = str(proc.get("name") or "").lower()
        return (0 if "eboot" in name else 1, -int(proc.get("pid") or 0))

    candidates.sort(key=rank)
    return candidates[0]


def _enrich_game(dbg, cfg, game):
    """Add the title ID from process_info when the process list has none."""
    if not isinstance(game, dict) or str(game.get("titleId") or "").strip():
        return game
    pid = int(game.get("pid") or 0)
    info_fn = getattr(dbg, "process_info", None)
    if not callable(info_fn) or pid <= 0:
        return game
    try:
        info = info_fn(cfg, pid)
    except Exception:
        return game
    if not isinstance(info, dict):
        return game
    enriched = dict(game)
    if info.get("titleId"):
        enriched["titleId"] = str(info.get("titleId") or "").upper()
    if info.get("name") and not enriched.get("name"):
        enriched["name"] = info.get("name")
    if info.get("path") and not enriched.get("path"):
        enriched["path"] = info.get("path")
    return enriched


def _find_game_for_title(dbg, cfg, processes, title_id):
    """When the process list has no title IDs, ask process_info for eboot processes."""
    info_fn = getattr(dbg, "process_info", None)
    if not callable(info_fn):
        return None
    for proc in processes or []:
        if not isinstance(proc, dict):
            continue
        name = str(proc.get("name") or "").lower()
        if "eboot" not in name:
            continue
        pid = int(proc.get("pid") or 0)
        if pid <= 0:
            continue
        try:
            info = info_fn(cfg, pid)
        except Exception:
            continue
        if isinstance(info, dict) and str(info.get("titleId") or "").upper() == title_id:
            merged = dict(proc)
            merged["titleId"] = title_id
            return merged
    return None


def status(cfg):
    """Check ps5debug-NG and show the running game (None when no game is running)."""
    dbg = _dbg()
    try:
        info = dbg.info(cfg)
    except dbg.DebuggerError as exc:
        raise _dbg_error(exc) from exc
    try:
        data = dbg.processes(cfg)
    except dbg.DebuggerError as exc:
        raise _dbg_error(exc) from exc
    processes = data.get("processes") if isinstance(data, dict) else []
    game = _enrich_game(dbg, cfg, _pick_game(processes))
    summary = _game_summary(game)
    if summary:
        message = "ps5debug-NG is on and a game is running (%s, pid %d)." % (summary["titleId"] or summary["name"], summary["pid"])
    else:
        message = "ps5debug-NG is on, but no game is running. Start the game, then try again."
    return {
        "ok": True,
        "debugger": info,
        "game": summary,
        "running": bool(summary),
        "message": message,
    }


# -- address plan -------------------------------------------------------------

def _maps_list(maps):
    if isinstance(maps, dict):
        maps = maps.get("maps")
    return maps if isinstance(maps, list) else []


def _module_base(dbg, maps, name):
    if not name:
        return 0
    try:
        return int(dbg.module_base(maps, name) or 0)
    except Exception:
        return 0


def plan(cheat, maps, process_name=""):
    """Resolve every step to a real address. Pure apart from debugger.module_base."""
    dbg = _dbg()
    rows = _maps_list(maps)
    module = str(cheat.get("process") or process_name or "").strip()
    base = _module_base(dbg, rows, module)
    mods = cheat.get("mods") or []
    writes = []
    skipped = []
    for mod_index, mod in enumerate(mods):
        mod_name = str((mod or {}).get("name") or ("Cheat %d" % (mod_index + 1)))[:200]
        for step in (mod or {}).get("steps") or []:
            label = step.get("label")
            section = int(step.get("section") or 0)
            absolute = bool(step.get("absolute"))
            offset = int(step.get("offset") or 0)
            if section > 0:
                skipped.append({
                    "mod": mod_index, "modName": mod_name, "label": label,
                    "reason": "uses module section %d, which the live cheat tool does not support" % section,
                })
                continue
            if absolute:
                address = offset
                if address <= 0:
                    skipped.append({
                        "mod": mod_index, "modName": mod_name, "label": label,
                        "reason": "has an absolute address of 0",
                    })
                    continue
            else:
                if not module:
                    skipped.append({
                        "mod": mod_index, "modName": mod_name, "label": label,
                        "reason": "does not name a module (for example eboot.bin)",
                    })
                    continue
                if base <= 0:
                    skipped.append({
                        "mod": mod_index, "modName": mod_name, "label": label,
                        "reason": "module %s is not loaded in the game (no base address found)" % module,
                    })
                    continue
                address = base + offset
            if address <= 0:
                skipped.append({
                    "mod": mod_index, "modName": mod_name, "label": label,
                    "reason": "resolved to address 0",
                })
                continue
            writes.append({
                "mod": mod_index,
                "modName": mod_name,
                "label": label,
                "address": address,
                "on": step["on"],
                "off": step.get("off") or b"",
                "section": 0,
                "absolute": absolute,
            })
    return {"ok": True, "process": module, "module_base": base, "writes": writes, "skipped": skipped}


def _current_game(cfg, title_id=""):
    dbg = _dbg()
    try:
        data = dbg.processes(cfg)
    except dbg.DebuggerError as exc:
        raise _dbg_error(exc) from exc
    processes = data.get("processes") if isinstance(data, dict) else []
    game = _pick_game(processes, title_id)
    if not game and title_id:
        game = _find_game_for_title(dbg, cfg, processes, title_id)
    if game:
        game = _enrich_game(dbg, cfg, game)
    if not game:
        if title_id:
            raise LiveCheatsError("%s is not running through ps5debug-NG. Start the game, then try again." % title_id)
        raise LiveCheatsError("No running game was found through ps5debug-NG. Start the game, then try again.")
    pid = int(game.get("pid") or 0)
    if pid <= 0:
        raise LiveCheatsError("The running game has no valid process ID.")
    try:
        maps_data = dbg.maps(cfg, pid)
    except dbg.DebuggerError as exc:
        raise _dbg_error(exc) from exc
    maps = maps_data.get("maps") if isinstance(maps_data, dict) else maps_data
    return game, pid, _maps_list(maps)


def _write_checked(cfg, pid, address, data, what):
    dbg = _dbg()
    try:
        dbg.write_memory(cfg, pid, address, data)
        back = dbg.read_memory(cfg, pid, address, len(data))
    except dbg.DebuggerError as exc:
        raise _dbg_error(exc) from exc
    if bytes(back or b"") != bytes(data):
        raise LiveCheatsError(
            "%s: the bytes read back from the game memory at 0x%X do not match what was written." % (what, address)
        )


def _rollback(cfg, pid, done, key):
    """Best effort: write the other byte set back for writes that already went in."""
    dbg = _dbg()
    for item in reversed(done):
        data = item.get(key)
        if not data:
            continue
        try:
            dbg.write_memory(cfg, pid, item["address"], data)
        except Exception:
            pass


def _mods_out(cheat, on_indexes):
    out = []
    for idx, mod in enumerate(cheat.get("mods") or []):
        out.append({
            "index": idx,
            "name": str((mod or {}).get("name") or ("Cheat %d" % (idx + 1)))[:200],
            "description": str((mod or {}).get("description") or "")[:400],
            "writes": len((mod or {}).get("steps") or []),
            "on": idx in on_indexes,
        })
    return out


def _state_key(tid, module):
    return "%s|%s" % (str(tid or "").upper(), str(module or "").lower())


# -- enable / disable ---------------------------------------------------------

def _enable(cfg, cheat, file_meta, game, pid, maps, title_id, mods):
    tidy = str(title_id or game.get("titleId") or "").upper() or _title_of_file(file_meta["file"])
    module = str(cheat.get("process") or "").strip() or "eboot.bin"
    plan_data = plan(cheat, maps, module)
    writes = plan_data["writes"]
    skip_by_mod = {}
    for item in plan_data["skipped"]:
        skip_by_mod.setdefault(item["mod"], item["reason"])
    mods_list = cheat.get("mods") or []
    skipped = []
    if mods is None:
        chosen = sorted({w["mod"] for w in writes})
        for idx in range(len(mods_list)):
            if idx not in chosen:
                # keep the reason only when every mod was skipped; a mod with no memory is normal
                pass
    else:
        if not isinstance(mods, (list, tuple)) or not mods:
            raise LiveCheatsError("Pick at least one cheat to turn on.")
        chosen = []
        for raw in mods:
            if isinstance(raw, bool) or not isinstance(raw, int):
                raise LiveCheatsError("The cheat list is not valid.")
            if raw < 0 or raw >= len(mods_list):
                raise LiveCheatsError("Cheat %s is not in this cheat file." % str(raw)[:10])
            if raw not in chosen:
                chosen.append(raw)
        chosen.sort()
        for idx in chosen:
            if idx in skip_by_mod:
                skipped.append({"mod": idx, "modName": str(mods_list[idx].get("name") or "")[:200],
                                "reason": skip_by_mod[idx]})
            elif not any(w["mod"] == idx for w in writes):
                skipped.append({"mod": idx, "modName": str(mods_list[idx].get("name") or "")[:200],
                                "reason": "has no memory writes for the running game"})
    todo = sorted((w for w in writes if w["mod"] in chosen), key=lambda w: (w["mod"], int(w.get("label") or 0)))
    if not todo:
        detail = plan_data["skipped"][0]["reason"] if plan_data["skipped"] else "No memory writes were found for the running game."
        raise LiveCheatsError("No cheat could be turned on. " + detail[0].upper() + detail[1:] + ".")
    done = []
    counts = {}
    for write in todo:
        what = "%s" % write["modName"]
        done.append(write)
        try:
            _write_checked(cfg, pid, write["address"], write["on"], what)
        except LiveCheatsError as exc:
            _rollback(cfg, pid, done, "off")
            raise LiveCheatsError(
                "The cheat %s did not apply correctly: %s The game's old bytes were put back where possible. "
                "No cheat was marked as on." % (write["modName"][:80], exc)
            ) from exc
        counts[write["mod"]] = counts.get(write["mod"], 0) + 1
    state = read_state()
    key = _state_key(tidy, module)
    entry = state["items"].get(key) or {}
    existing = {m["index"]: m for m in entry.get("mods") or []}
    for idx in counts:
        existing[idx] = {"index": idx, "name": str(mods_list[idx].get("name") or "")[:200]}
    state["items"][key] = {
        "titleId": tidy,
        "process": module,
        "gameName": str(cheat.get("name") or "")[:160],
        "file": {"source": file_meta.get("source"), "format": file_meta.get("format"), "file": file_meta.get("file")},
        "mods": [existing[i] for i in sorted(existing)],
        "updated": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    saved = write_state(state)
    on_indexes = {m["index"] for m in saved["items"].get(key, {}).get("mods", [])}
    applied = [{"mod": idx, "name": str(mods_list[idx].get("name") or "")[:200], "writes": n}
               for idx, n in sorted(counts.items())]
    message = "Turned on %d cheat%s for %s (%s, pid %d). Turn them off here or start another game to reset." % (
        len(applied), "" if len(applied) == 1 else "s", tidy or "this game", module, pid,
    )
    if skipped:
        message += " %d cheat%s could not be turned on: %s." % (
            len(skipped), "" if len(skipped) == 1 else "s", skipped[0]["reason"],
        )
    return {
        "ok": True,
        "pid": pid,
        "titleId": tidy,
        "process": module,
        "game": _game_summary(game),
        "gameName": str(cheat.get("name") or ""),
        "file": {"source": file_meta.get("source"), "format": file_meta.get("format"), "file": file_meta.get("file")},
        "applied": applied,
        "skipped": skipped,
        "mods": _mods_out(cheat, on_indexes),
        "state": [m["name"] for m in saved["items"].get(key, {}).get("mods", [])],
        "message": message,
    }


def _disable(cfg, cheat, file_meta, game, pid, maps, title_id, mods, state, key, entry):
    tidy = str(title_id or game.get("titleId") or "").upper() or _title_of_file(file_meta["file"])
    module = str(cheat.get("process") or entry.get("process") or "").strip() or "eboot.bin"
    plan_data = plan(cheat, maps, module)
    writes = plan_data["writes"]
    mods_list = cheat.get("mods") or []
    if mods is None:
        targets = sorted(m["index"] for m in entry.get("mods") or [])
    else:
        if not isinstance(mods, (list, tuple)) or not mods:
            raise LiveCheatsError("Pick at least one cheat to turn off.")
        targets = []
        for raw in mods:
            if isinstance(raw, bool) or not isinstance(raw, int):
                raise LiveCheatsError("The cheat list is not valid.")
            if raw < 0 or raw >= len(mods_list):
                raise LiveCheatsError("Cheat %s is not in this cheat file." % str(raw)[:10])
            if raw not in targets:
                targets.append(raw)
        targets.sort()
    skipped = []
    done = []
    counts = {}
    turned_off = []
    for idx in targets:
        name = str((mods_list[idx] if idx < len(mods_list) else {}).get("name") or ("Cheat %d" % (idx + 1)))[:200]
        todo = sorted((w for w in writes if w["mod"] == idx), key=lambda w: int(w.get("label") or 0))
        if not todo:
            skipped.append({"mod": idx, "modName": name, "reason": "has no memory writes for the running game"})
            continue
        if any(not w.get("off") for w in todo):
            skipped.append({"mod": idx, "modName": name,
                            "reason": "the cheat file has no off bytes for this cheat, so it cannot be turned off from here"})
            continue
        mod_done = []
        failed = None
        for write in todo:
            mod_done.append(write)
            try:
                _write_checked(cfg, pid, write["address"], write["off"], name)
            except LiveCheatsError as exc:
                failed = exc
                break
        if failed:
            # put the on bytes back for the part of this mod that was already turned off
            _rollback(cfg, pid, mod_done, "on")
            # earlier mods that did turn off stay off in the state file
            if turned_off:
                _save_disabled(state, key, title_id, entry, turned_off)
            raise LiveCheatsError(
                "The cheat %s did not turn off correctly: %s The bytes were put back where possible." % (name[:80], failed)
            ) from failed
        done.extend(mod_done)
        counts[idx] = len(mod_done)
        turned_off.append(idx)
    if turned_off:
        on_indexes = _save_disabled(state, key, title_id, entry, turned_off)
    else:
        on_indexes = {m["index"] for m in entry.get("mods") or []}
    applied = [{"mod": idx, "name": str((mods_list[idx] if idx < len(mods_list) else {}).get("name") or "")[:200], "writes": n}
               for idx, n in sorted(counts.items())]
    if applied:
        message = "Turned off %d cheat%s for %s (%s, pid %d)." % (
            len(applied), "" if len(applied) == 1 else "s", tidy or "this game", module, pid,
        )
    else:
        message = "No live cheats are marked as on for this game."
    if skipped:
        message += " %d cheat%s could not be turned off: %s." % (
            len(skipped), "" if len(skipped) == 1 else "s", skipped[0]["reason"],
        )
    names = [m["name"] for m in state["items"].get(key, {}).get("mods", [])]
    return {
        "ok": True,
        "pid": pid,
        "titleId": tidy,
        "process": module,
        "game": _game_summary(game),
        "gameName": str(cheat.get("name") or ""),
        "file": {"source": file_meta.get("source"), "format": file_meta.get("format"), "file": file_meta.get("file")},
        "applied": applied,
        "skipped": skipped,
        "mods": _mods_out(cheat, on_indexes),
        "state": names,
        "message": message,
    }


def _save_disabled(state, key, title_id, entry, turned_off):
    """Remove turned-off mods from the state file. Returns the indexes still on."""
    current = state["items"].get(key) or entry or {}
    keep = [m for m in current.get("mods") or [] if m["index"] not in set(turned_off)]
    if keep:
        current = dict(current)
        current["mods"] = keep
        current["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
        state["items"][key] = current
    else:
        state["items"].pop(key, None)
    saved = write_state(state)
    state["items"] = saved["items"]
    return {m["index"] for m in state["items"].get(key, {}).get("mods", [])}


def apply(cfg, source, fmt, file, title_id="", mods=None, enable=True):
    """Turn the chosen cheat mods on (default) or off in the running game."""
    loaded = load_file(source, fmt, file)
    cheat = parse_cheat(loaded["fmt"], loaded["text"], loaded["file"])
    file_meta = {"source": loaded["source"], "format": loaded["fmt"], "file": loaded["file"]}
    title_id = str(title_id or "").strip().upper()
    game, pid, maps = _current_game(cfg, title_id)
    if enable:
        return _enable(cfg, cheat, file_meta, game, pid, maps, title_id, mods)
    state = read_state()
    tidy = title_id or str(game.get("titleId") or "").upper() or _title_of_file(file_meta["file"])
    module = str(cheat.get("process") or "").strip() or "eboot.bin"
    key = _state_key(tidy, module)
    entry = state["items"].get(key) or {}
    if mods is None and not entry.get("mods"):
        return {
            "ok": True, "pid": pid, "titleId": tidy, "process": module, "game": _game_summary(game),
            "gameName": str(cheat.get("name") or ""), "file": file_meta,
            "applied": [], "skipped": [], "mods": _mods_out(cheat, set()), "state": [],
            "message": "No live cheats are marked as on for this game.",
        }
    return _disable(cfg, cheat, file_meta, game, pid, maps, title_id, mods, state, key, entry)


def disable_all(cfg, title_id=""):
    """Turn off every live cheat that the state file marks as on for the running game."""
    state = read_state()
    title_id = str(title_id or "").strip().upper()
    game, pid, maps = _current_game(cfg, title_id)
    tidy = title_id or str(game.get("titleId") or "").upper()
    keys = [k for k, v in state["items"].items() if tidy and str(v.get("titleId") or "").upper() == tidy]
    if not keys:
        return {
            "ok": True, "pid": pid, "titleId": tidy, "process": "", "game": _game_summary(game),
            "applied": [], "skipped": [], "mods": [], "state": [],
            "message": "No live cheats are marked as on for this game.",
        }
    applied = []
    skipped = []
    mods = []
    names = []
    for key in keys:
        entry = state["items"].get(key) or {}
        file_meta = entry.get("file") or {}
        try:
            loaded = load_file(file_meta.get("source"), file_meta.get("format"), file_meta.get("file"))
            cheat = parse_cheat(loaded["fmt"], loaded["text"], loaded["file"])
        except LiveCheatsError as exc:
            skipped.append({"mod": -1, "modName": file_meta.get("file") or "", "reason": str(exc)})
            continue
        result = _disable(cfg, cheat, file_meta, game, pid, maps, title_id, None, state, key, entry)
        applied.extend(result["applied"])
        skipped.extend(result["skipped"])
        mods = result["mods"]
        names = result["state"]
    if applied:
        message = "Turned off %d cheat%s for %s (%s, pid %d)." % (
            len(applied), "" if len(applied) == 1 else "s", tidy or "this game",
            str(game.get("name") or "game"), pid,
        )
    else:
        message = "No live cheats were turned off for this game."
    if skipped:
        message += " %d part%s could not be turned off: %s." % (
            len(skipped), "" if len(skipped) == 1 else "s", skipped[0]["reason"],
        )
    return {
        "ok": True,
        "pid": pid,
        "titleId": tidy,
        "process": str(game.get("name") or ""),
        "game": _game_summary(game),
        "applied": applied,
        "skipped": skipped,
        "mods": mods,
        "state": names,
        "message": message,
    }
