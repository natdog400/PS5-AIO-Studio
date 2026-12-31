"""Check the backups kept on this PC.

Three backup groups are checked:

- ``saves``: ``data/saves/<user>/<platform>/<title ID>`` (from ps5link/saves.py).
  Each folder has a metadata file (ps5-aio-studio-save.json) with the file count
  and the size; the quick check compares the files on disk with it.
- ``trophies``: ``data/backups/trophies/<user>/<platform>/<folder>``
  (from ps5link/trophies.py). No metadata file is stored, so the quick check only
  counts the files.
- ``dumps``: ``data/dumps/<folder>`` (from ps5link/dumper.py).

The quick check counts files and bytes and checks them against the saved
metadata and against the last hash manifest when one exists. The deep check
also reads every file and compares its SHA-256 with the manifest. When no
manifest exists yet, the deep check writes one to
``data/backups/hash-manifest/<kind>.json`` ("hashes saved"). The last result is
kept in ``data/backups/backup-check.json``.

Nothing here writes to the PS5; only this PC is read.
"""

import hashlib
import json
import os
import threading
import time

from . import settings

KINDS = ("saves", "trophies", "dumps")
KIND_LABEL = {"saves": "saves", "trophies": "trophies", "dumps": "game dumps"}
SAVE_META_NAMES = ("ps5-aio-studio-save.json", "prospero-save.json")
RESULT_NAME = "backup-check.json"
MANIFEST_DIR_NAME = "hash-manifest"
HASH_CHUNK = 1024 * 1024
MAX_PROBLEMS = 40


class BackupCheckError(Exception):
    pass


_lock = threading.RLock()
_thread = None


def _default_job():
    return {
        "active": False, "state": "idle", "kind": "", "deep": False,
        "done": 0, "total": 0, "bytes": 0, "totalBytes": 0, "current": "",
        "result": {}, "started": 0, "finished": 0, "error": "", "message": "",
    }


_job = _default_job()


def _now_text(ts=None):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(ts or time.time())))


def _fmt(size):
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return ("%d B" % value) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024
    return "%d B" % size


def _root(kind):
    if kind == "saves":
        return settings.SAVES_DIR
    if kind == "trophies":
        return os.path.join(settings.BACKUP_DIR, "trophies")
    return settings.DUMPS_DIR


def _manifest_path(kind):
    return os.path.join(settings.BACKUP_DIR, MANIFEST_DIR_NAME, kind + ".json")


def _result_path():
    return os.path.join(settings.BACKUP_DIR, RESULT_NAME)


def _load_manifest(kind):
    try:
        with open(_manifest_path(kind), "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _read_save_meta(folder):
    for name in SAVE_META_NAMES:
        try:
            with open(os.path.join(folder, name), "r", encoding="utf-8") as handle:
                data = json.load(handle)
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            continue
    return {}


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _backup_folders(kind, root):
    """Return [(label, folder path)] for every backup folder of one kind."""
    out = []
    if not os.path.isdir(root):
        return out
    if kind == "dumps":
        for name in sorted(os.listdir(root), key=str.lower):
            path = os.path.join(root, name)
            if os.path.isdir(path):
                out.append((name, path))
        return out
    for user in sorted(os.listdir(root), key=str.lower):
        user_dir = os.path.join(root, user)
        if not os.path.isdir(user_dir):
            continue
        for platform in sorted(os.listdir(user_dir), key=str.lower):
            plat_dir = os.path.join(user_dir, platform)
            if not os.path.isdir(plat_dir):
                continue
            for name in sorted(os.listdir(plat_dir), key=str.lower):
                folder = os.path.join(plat_dir, name)
                if not os.path.isdir(folder):
                    continue
                # Only the known save/trophy layouts count as backups.
                if kind == "saves" and platform not in ("ps5", "ps4"):
                    continue
                out.append((posix_rel(folder, root), folder))
    return out


def posix_rel(path, root):
    return os.path.relpath(path, root).replace(os.sep, "/")


def _collect(kind):
    """Count the files of one kind and check the metadata files."""
    root = _root(kind)
    folders = _backup_folders(kind, root)
    entries = {}
    files = 0
    total_bytes = 0
    problems = []
    errors = 0
    for label, folder in folders:
        local_files = 0
        local_bytes = 0
        for current, _dirs, names in os.walk(folder):
            for name in sorted(names):
                full = os.path.join(current, name)
                if kind == "saves" and current == folder and name in SAVE_META_NAMES:
                    continue
                try:
                    size = os.path.getsize(full)
                except OSError:
                    size = 0
                    errors += 1
                    if len(problems) < MAX_PROBLEMS:
                        problems.append("Cannot read %s." % posix_rel(full, root))
                rel = posix_rel(full, root)
                entries[rel] = size
                local_files += 1
                local_bytes += size
        files += local_files
        total_bytes += local_bytes
        if kind == "saves":
            meta = _read_save_meta(folder)
            if not meta:
                errors += 1
                if len(problems) < MAX_PROBLEMS:
                    problems.append("Save backup %s has no metadata file." % label)
                continue
            bad = []
            if _is_int(meta.get("files")) and meta["files"] != local_files:
                bad.append("metadata says %d files, found %d" % (meta["files"], local_files))
            if _is_int(meta.get("size")) and meta["size"] != local_bytes:
                bad.append("metadata says %s, found %s" % (_fmt(meta["size"]), _fmt(local_bytes)))
            if bad:
                errors += 1
                if len(problems) < MAX_PROBLEMS:
                    problems.append("Save backup %s: %s." % (label, "; ".join(bad)))
    return {
        "root": root, "folders": folders, "entries": entries,
        "backups": len(folders), "files": files, "bytes": total_bytes,
        "problems": problems, "errors": errors,
    }


def _sha256(path, on_bytes=None):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(HASH_CHUNK)
            if not block:
                break
            digest.update(block)
            if on_bytes is not None:
                on_bytes(len(block))
    return digest.hexdigest()


def _save_manifest(kind, root, entries, hashes):
    path = _manifest_path(kind)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {
        "kind": kind,
        "updated": _now_text(),
        "root": root,
        "entries": {
            rel: {"size": entries[rel], "sha256": hashes[rel]}
            for rel in sorted(hashes)
        },
    }
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, sort_keys=True)
    os.replace(temp, path)


def _progress(**values):
    with _lock:
        _job.update(values)


def _check_kind(kind, deep):
    data = _collect(kind)
    entries = data["entries"]
    root = data["root"]
    problems = list(data["problems"])
    errors = data["errors"]
    manifest = _load_manifest(kind)
    ref = manifest.get("entries") if isinstance(manifest.get("entries"), dict) else None
    missing = 0
    changed = 0
    added = 0
    manifest_saved = False
    hashes = {}

    def add_problem(text):
        if len(problems) < MAX_PROBLEMS:
            problems.append(text)

    if not deep:
        if ref is not None:
            for rel in sorted(ref):
                want = ref.get(rel) if isinstance(ref.get(rel), dict) else {}
                if rel not in entries:
                    missing += 1
                    add_problem("Missing file: %s" % rel)
                elif _is_int(want.get("size")) and want["size"] != entries[rel]:
                    changed += 1
                    add_problem("Size changed: %s" % rel)
        _progress(done=data["files"], total=data["files"], bytes=data["bytes"],
                  totalBytes=data["bytes"], current="")
    else:
        order = sorted(entries)
        total_files = len(order)
        total_bytes = data["bytes"]
        _progress(done=0, total=total_files, bytes=0, totalBytes=total_bytes, current="")
        if ref is not None:
            for rel in sorted(ref):
                if rel not in entries:
                    missing += 1
                    add_problem("Missing file: %s" % rel)
        hashed_bytes = 0
        for index, rel in enumerate(order):
            full = os.path.join(root, *rel.split("/"))
            _progress(current=rel)
            box = {"n": 0}
            base = hashed_bytes

            def on_bytes(count, base=base, box=box):
                box["n"] += count
                _progress(bytes=base + box["n"])

            try:
                sha = _sha256(full, on_bytes)
            except OSError as exc:
                errors += 1
                add_problem("Cannot read %s: %s" % (rel, exc))
                hashed_bytes += entries[rel]
                _progress(done=index + 1, bytes=hashed_bytes)
                continue
            hashed_bytes += entries[rel]
            hashes[rel] = sha
            if ref is not None:
                want = ref.get(rel)
                if want is None:
                    added += 1
                else:
                    want = want if isinstance(want, dict) else {}
                    if str(want.get("sha256") or "") != sha or (
                        _is_int(want.get("size")) and want["size"] != entries[rel]
                    ):
                        changed += 1
                        add_problem("Content changed: %s" % rel)
            _progress(done=index + 1, bytes=hashed_bytes)
        if ref is None:
            try:
                _save_manifest(kind, root, entries, hashes)
                manifest_saved = True
            except OSError as exc:
                errors += 1
                add_problem("Cannot save the hash manifest: %s" % exc)

    result = {
        "ok": bool(errors == 0 and missing == 0 and changed == 0),
        "backups": data["backups"],
        "files": data["files"],
        "bytes": data["bytes"],
        "missing": missing,
        "changed": changed,
        "errors": errors,
        "manifestSaved": manifest_saved,
        "compared": bool(ref is not None),
        "added": added,
        "problems": problems[:MAX_PROBLEMS],
    }
    return result


def _summary(results, deep):
    parts = []
    total_files = 0
    total_bytes = 0
    bad = 0
    for kind in KINDS:
        res = results.get(kind)
        if not res:
            continue
        total_files += int(res.get("files") or 0)
        total_bytes += int(res.get("bytes") or 0)
        if not res.get("ok"):
            bad += 1
        saved = " (hashes saved)" if res.get("manifestSaved") else ""
        parts.append("%s: %d backup(s), %d file(s), %s%s" % (
            KIND_LABEL[kind], res["backups"], res["files"], _fmt(res["bytes"]), saved,
        ))
    head = ("Deep check" if deep else "Quick check") + ": " + ("all clean" if bad == 0 else "%d group(s) with problems" % bad)
    return head + ". " + "; ".join(parts) + ". Total %d file(s), %s." % (total_files, _fmt(total_bytes))


def _worker(kinds, deep):
    global _thread
    try:
        results = {}
        for index, kind in enumerate(kinds):
            _progress(message="Checking %s (%d of %d)..." % (KIND_LABEL[kind], index + 1, len(kinds)),
                      current="", done=0, total=0, bytes=0, totalBytes=0)
            results[kind] = _check_kind(kind, deep)
        summary = _summary(results, deep)
        stored = {
            "updated": _now_text(), "ts": time.time(), "kind": "all" if len(kinds) > 1 else kinds[0],
            "deep": bool(deep), "result": results, "message": summary,
        }
        try:
            path = _result_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            temp = path + ".tmp"
            with open(temp, "w", encoding="utf-8") as handle:
                json.dump(stored, handle, indent=2)
            os.replace(temp, path)
        except OSError:
            pass
        _progress(active=False, state="done", result=results, finished=time.time(),
                  message=summary, error="")
    except Exception as exc:  # keep the job status readable for the page
        _progress(active=False, state="error", error=str(exc), message=str(exc),
                  finished=time.time())
    finally:
        with _lock:
            if _thread is threading.current_thread():
                _thread = None


def status():
    """Return {"ok": True, "job": {...}, "last": {...}} for the backup check."""
    with _lock:
        job = dict(_job)
        job["result"] = json.loads(json.dumps(job.get("result") or {}))
        total = int(job.get("total") or 0)
        if job.get("active") and total:
            job["percent"] = max(0, min(100, int(int(job.get("done") or 0) * 100 / total)))
        elif job.get("state") == "done":
            job["percent"] = 100
        else:
            job["percent"] = 0
    return {"ok": True, "job": job, "last": last_result()}


def last_result():
    """The last saved check result from data/backups/backup-check.json, or {}."""
    try:
        with open(_result_path(), "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def start(kind="all", deep=False):
    """Start a backup check in the background. One check runs at a time."""
    global _thread
    text = str(kind or "all").strip().lower() or "all"
    if text == "all":
        kinds = list(KINDS)
    elif text in KINDS:
        kinds = [text]
    else:
        raise BackupCheckError("kind must be all, saves, trophies or dumps.")
    with _lock:
        if _job.get("active"):
            raise BackupCheckError("A backup check is already running. Wait for it to finish.")
        _job.clear()
        _job.update(_default_job())
        _job.update({
            "active": True, "state": "running", "kind": text, "deep": bool(deep),
            "started": time.time(), "message": "Starting...",
        })
        thread = threading.Thread(target=_worker, args=(kinds, bool(deep)), name="backup-check", daemon=True)
        _thread = thread
        thread.start()
    out = status()
    out["message"] = "Checking backups on this PC..."
    return out


def reset():
    """Clear in-memory state (for tests)."""
    global _thread
    with _lock:
        thread = _thread
        _thread = None
        _job.clear()
        _job.update(_default_job())
    if thread is not None and thread is not threading.current_thread():
        try:
            thread.join(timeout=2.0)
        except RuntimeError:
            pass
