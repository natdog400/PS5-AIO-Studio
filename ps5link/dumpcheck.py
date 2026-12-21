"""Health check and duplicate report for game dumps saved on this PC."""

import hashlib
import json
import os
import threading
import time

from . import dumper, settings

MIN_DUP_SIZE = 64 * 1024
HASH_LIMIT_ROWS = 40

_lock = threading.Lock()
_state = {
    "active": False, "state": "idle", "message": "", "folder": "",
    "done": 0, "total": 0, "result": None, "error": "", "cancel": False,
    "started": 0, "finished": 0,
}


class DumpCheckError(Exception):
    pass


def status():
    with _lock:
        out = dict(_state)
    return out


def cancel():
    with _lock:
        if not _state["active"]:
            return False
        _state["cancel"] = True
    return True


def _set(**values):
    with _lock:
        _state.update(values)


def _cancelled():
    with _lock:
        return bool(_state["cancel"])


def _sha256(path, hash_cache):
    key = (path, os.path.getsize(path), os.path.getmtime(path))
    if key in hash_cache:
        return hash_cache[key]
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            if _cancelled():
                raise _Cancelled()
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    value = digest.hexdigest()
    hash_cache[key] = value
    return value


class _Cancelled(Exception):
    pass


def _fmt(size):
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return ("%d B" % value) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024
    return "%d B" % size


def _check_folder(folder):
    path = dumper.local_dump_dir(folder)
    if not os.path.isdir(path):
        raise DumpCheckError("The dump folder %s is not on this PC." % folder)
    files = 0
    size = 0
    zero = []
    big_files = []
    has_eboot = False
    has_param = False
    eboot_size = 0
    for current, _dirs, names in os.walk(path):
        for name in names:
            if _cancelled():
                raise _Cancelled()
            full = os.path.join(current, name)
            rel = os.path.relpath(full, path).replace("\\", "/")
            try:
                stat = os.stat(full)
            except OSError:
                continue
            files += 1
            size += stat.st_size
            if stat.st_size == 0:
                if len(zero) < 20:
                    zero.append(rel)
            elif stat.st_size >= MIN_DUP_SIZE:
                big_files.append((full, rel, stat.st_size))
            if rel == "eboot.bin":
                has_eboot = True
                eboot_size = stat.st_size
            if rel.lower() == "sce_sys/param.json":
                has_param = True
    issues = []
    if zero:
        issues.append("%d zero-byte file%s (for example %s)" % (
            len(zero), "" if len(zero) == 1 else "s", ", ".join(zero[:3])
        ))
    is_dlc = dumper.is_dlc_folder(folder)
    if not is_dlc and dumper.is_game_folder(folder):
        if not has_eboot:
            issues.append("eboot.bin is missing")
        elif eboot_size == 0:
            issues.append("eboot.bin is empty")
        if not has_param:
            issues.append("sce_sys/param.json is missing")
    info_path = os.path.join(settings.DUMPS_DIR, folder + dumper.INFO_SUFFIX)
    info = {}
    info_note = ""
    if os.path.isfile(info_path):
        try:
            with open(info_path, "r", encoding="utf-8") as f:
                raw = f.read(256 * 1024)
            info = dumper._parse_info(raw)
        except (OSError, ValueError):
            info = {}
        try:
            info_bytes = int(info.get("bytes") or 0)
        except (TypeError, ValueError):
            info_bytes = 0
        if info_bytes and size and info_bytes != size:
            info_note = "dump-info says %s, files add up to %s" % (_fmt(info_bytes), _fmt(size))
            issues.append(info_note)
    return {
        "folder": folder,
        "path": path,
        "kind": "dlc" if is_dlc else ("game" if dumper.is_game_folder(folder) else "other"),
        "titleId": dumper.folder_title_id(folder),
        "files": files,
        "bytes": size,
        "zeroFiles": len(zero),
        "issues": issues,
        "hasInfo": os.path.isfile(info_path),
    }, big_files


def _scan(folder_filter):
    root = settings.DUMPS_DIR
    settings.ensure_dirs()
    if folder_filter:
        folders = [dumper.safe_folder(folder_filter)]
    else:
        try:
            folders = sorted(
                (entry.name for entry in os.scandir(root)
                 if entry.is_dir(follow_symlinks=False) and not entry.name.startswith(".")),
                key=str.lower,
            )
        except OSError:
            folders = []
    _set(total=len(folders), done=0, message="Scanning %d dump folder%s..." % (len(folders), "" if len(folders) == 1 else "s"))
    if not folders:
        return {
            "folders": [], "totals": {"folders": 0, "files": 0, "bytes": 0, "issues": 0},
            "duplicates": [], "duplicatesWasted": 0, "duplicateFiles": 0,
            "message": "There are no dump folders in data/dumps yet.",
        }
    report = []
    candidates = {}
    total_files = 0
    total_bytes = 0
    for index, folder in enumerate(folders):
        _set(message="Checking %s..." % folder)
        try:
            entry, big_files = _check_folder(folder)
        except DumpCheckError:
            raise
        except OSError as exc:
            entry = {"folder": folder, "path": "", "kind": "other", "titleId": "", "files": 0, "bytes": 0,
                     "zeroFiles": 0, "issues": ["Cannot read the folder: %s" % exc], "hasInfo": False}
            big_files = []
        report.append(entry)
        total_files += entry["files"]
        total_bytes += entry["bytes"]
        for full, rel, size in big_files:
            candidates.setdefault(size, []).append((full, folder, rel))
        _set(done=index + 1)
    # Duplicate files: only same-size files can be equal, so hash those groups only.
    hash_cache = {}
    duplicates = []
    wasted = 0
    dup_files = 0
    groups = [(size, items) for size, items in candidates.items() if len(items) > 1]
    groups.sort(key=lambda pair: pair[0] * (len(pair[1]) - 1), reverse=True)
    processed = 0
    for size, items in groups:
        if len(duplicates) >= HASH_LIMIT_ROWS:
            break
        by_hash = {}
        for full, folder, rel in items[:200]:
            if _cancelled():
                raise _Cancelled()
            try:
                digest = _sha256(full, hash_cache)
            except OSError:
                continue
            by_hash.setdefault(digest, []).append({"folder": folder, "file": rel})
        if processed % 10 == 0:
            _set(message="Comparing same-size files (%d of %d groups)..." % (processed, len(groups)))
        processed += 1
        for digest, paths in by_hash.items():
            if len(paths) > 1:
                extra = size * (len(paths) - 1)
                wasted += extra
                dup_files += len(paths) - 1
                duplicates.append({
                    "size": size, "hash": digest[:16],
                    "files": paths[:12], "count": len(paths), "wasted": extra,
                })
    duplicates.sort(key=lambda item: item["wasted"], reverse=True)
    issues_total = sum(len(item["issues"]) for item in report)
    message = (
        "Checked %d folder%s: %d files, %s. %d issue%s found. %d duplicate file%s waste %s." % (
            len(report), "" if len(report) == 1 else "s", total_files, _fmt(total_bytes),
            issues_total, "" if issues_total == 1 else "s",
            dup_files, "" if dup_files == 1 else "s", _fmt(wasted),
        )
    )
    return {
        "folders": report,
        "totals": {"folders": len(report), "files": total_files, "bytes": total_bytes, "issues": issues_total},
        "duplicates": duplicates[:HASH_LIMIT_ROWS],
        "duplicatesWasted": wasted,
        "duplicateFiles": dup_files,
        "message": message,
    }


def _worker(folder_filter):
    try:
        result = _scan(folder_filter)
        _set(active=False, state="done", result=result, message=result["message"], finished=time.time())
    except _Cancelled:
        _set(active=False, state="cancelled", message="Health check cancelled.", finished=time.time())
    except Exception as exc:
        _set(active=False, state="error", error=str(exc), message=str(exc), finished=time.time())


def start(folder=""):
    folder = str(folder or "").strip()
    if folder:
        try:
            folder = dumper.safe_folder(folder)
        except dumper.DumperError as exc:
            raise DumpCheckError(str(exc)) from exc
    with _lock:
        if _state["active"]:
            raise DumpCheckError("A dump health check is already running.")
        _state.update({
            "active": True, "state": "running", "message": "Starting...", "folder": folder,
            "done": 0, "total": 0, "result": None, "error": "", "cancel": False,
            "started": time.time(), "finished": 0,
        })
    thread = threading.Thread(target=_worker, args=(folder,), name="dumpcheck", daemon=True)
    thread.start()
    return status()
