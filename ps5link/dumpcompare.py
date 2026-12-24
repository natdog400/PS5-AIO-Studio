"""Compare a game dump on this PC with its copy on the PS5, file by file.

The PS5 shell has no sha256sum, so the PS5 file hash is computed by reading the
remote file over FTP into SHA-256 on this PC (nothing is saved to disk). Files
are compared by relative path, size and SHA-256. Every file is hashed: there is
no file-count or size limit, so a very large game dump can be checked too. The
job runs in the background and can be stopped. No file on the PC or on the PS5 is
changed or deleted.
"""

import hashlib
import os
import posixpath
import threading
import time

from . import dumper, ftpclient, settings

HASH_WORKERS = 8  # parallel FTP connections for hashing; one connection is slow on many files
MAX_DEPTH = 32
MAX_ROWS = 100

_lock = threading.Lock()
_thread = None
_state = {
    "active": False, "state": "idle", "message": "", "folder": "", "mount": "", "remote": "",
    "total": 0, "done": 0, "bytesTotal": 0, "bytesDone": 0, "currentFile": "",
    "matches": 0, "mismatchCount": 0, "missingOnPs5": 0, "extraOnPs5": 0, "hashSkipped": 0,
    "mismatches": [], "skipped": [], "result": None, "error": "", "cancel": False,
    "started": 0.0, "finished": 0.0,
}


class DumpCompareError(Exception):
    pass


def status():
    with _lock:
        out = dict(_state)
    out["active"] = out["state"] in ("starting", "running")
    return out


def cancel():
    with _lock:
        if _state["state"] not in ("starting", "running"):
            return False
        _state["cancel"] = True
    return True


def _set(**values):
    with _lock:
        _state.update(values)


def _cancelled():
    with _lock:
        return bool(_state["cancel"])


def _sha256_local(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            if _cancelled():
                raise _Cancelled()
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


class _Cancelled(Exception):
    pass


def _fmt(size):
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return ("%d B" % value) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024
    return "%d B" % size


def _local_files(root):
    out = {}
    for current, dirs, names in os.walk(root):
        dirs.sort()
        for name in sorted(names):
            if _cancelled():
                raise _Cancelled()
            full = os.path.join(current, name)
            if not os.path.isfile(full):
                continue
            rel = os.path.relpath(full, root).replace("\\", "/")
            try:
                out[rel] = os.path.getsize(full)
            except OSError:
                continue
    return out


def _remote_files(client, root):
    out = {}

    def walk(folder, rel, depth):
        if depth > MAX_DEPTH:
            raise DumpCompareError("The PS5 folder is nested too deeply.")
        for entry in client.listdir(folder):
            if _cancelled():
                raise _Cancelled()
            name = str(entry.get("name") or "")
            if not name or name in (".", "..") or "/" in name or "\\" in name:
                continue
            child = posixpath.join(rel, name) if rel else name
            if entry.get("dir"):
                walk(entry["path"], child, depth + 1)
            else:
                out[child] = int(entry.get("size") or 0)

    walk(root, "", 0)
    return out


def _candidate_paths(folder):
    mounts = ["/data"] + ["/mnt/usb%d" % i for i in range(8)] + ["/mnt/ext%d" % i for i in range(2)]
    order = (dumper.DUMP_SUBDIR, dumper.PLAY_SUBDIR) if dumper.is_dlc_folder(folder) else (dumper.PLAY_SUBDIR, dumper.DUMP_SUBDIR)
    paths = []
    for rel in order:
        for mount in mounts:
            path = posixpath.join(mount, rel, folder)
            if path not in paths:
                paths.append(path)
    return paths


def _find_remote(client, folder, mount):
    if mount:
        mount = dumper.safe_mount(mount)
        path = dumper.upload_remote(mount, folder)
        try:
            client.listdir(path)
        except ftpclient.FTPError:
            raise DumpCompareError("The dump folder %s was not found on the PS5 at %s." % (folder, path))
        return mount, path
    found = []
    for path in _candidate_paths(folder):
        try:
            client.listdir(path)
        except ftpclient.FTPError:
            continue
        if path not in found:
            found.append(path)
    if not found:
        raise DumpCompareError(
            "The dump folder %s was not found on the PS5. Copy it to the PS5 first, or check the drive."
            % folder
        )
    if len(found) > 1:
        raise DumpCompareError(
            "The dump folder %s was found in more than one place on the PS5: %s. Remove the extra copy, then compare again."
            % (folder, ", ".join(found))
        )
    path = found[0]
    for mount in ["/data"] + ["/mnt/usb%d" % i for i in range(8)] + ["/mnt/ext%d" % i for i in range(2)]:
        if path.startswith(mount + "/"):
            return mount, path
    return "", path


def _row(mismatches, rel, kind, detail, extra=None):
    if len(mismatches) >= MAX_ROWS:
        return
    item = {"file": rel, "kind": kind, "detail": detail}
    if extra:
        item.update(extra)
    mismatches.append(item)


def _worker(cfg, folder, mount):
    try:
        _set(state="running", started=time.time(), message="Reading the dump on this PC...")
        local_dir = dumper.local_dump_dir(folder)
        if not os.path.isdir(local_dir):
            raise DumpCompareError("The dump folder %s is not on this PC." % folder)
        local = _local_files(local_dir)
        _set(total=len(local), bytesTotal=sum(local.values()), message="Looking for the dump on the PS5...")
        with ftpclient.PS5FTP(cfg) as client:
            found_mount, remote_root = _find_remote(client, folder, mount)
            _set(mount=found_mount, remote=remote_root, message="Reading the files on the PS5...")
            remote = _remote_files(client, remote_root)

        mismatches = []
        matches = missing = extra_count = other_mismatch = 0
        bytes_done = 0
        total = len(local)
        _set(message="Comparing files and hashes...", bytesDone=0)

        to_hash = []
        done_checked = 0
        for rel in sorted(local):
            if _cancelled():
                raise _Cancelled()
            size = local[rel]
            _set(currentFile=rel, message="Comparing %s" % rel)
            if rel not in remote:
                missing += 1
                done_checked += 1
                _row(mismatches, rel, "missing_on_ps5", "not on the PS5 copy")
                continue
            remote_size = remote[rel]
            if remote_size != size:
                other_mismatch += 1
                done_checked += 1
                _row(
                    mismatches, rel, "size",
                    "size differs: PC %s, PS5 %s" % (_fmt(size), _fmt(remote_size)),
                    {"pcSize": size, "ps5Size": remote_size},
                )
                continue
            to_hash.append((rel, posixpath.join(remote_root, rel)))

        # Hash files over a few FTP connections: one connection is slow on many files.
        done = done_checked
        agg_lock = threading.Lock()
        abort = threading.Event()
        cancelled_flag = threading.Event()
        errors = []
        index = [0]
        _set(done=done, bytesDone=0)

        def hash_worker():
            nonlocal done, matches, other_mismatch, bytes_done
            try:
                with ftpclient.PS5FTP(cfg) as client:
                    while not abort.is_set() and not _cancelled():
                        with agg_lock:
                            if index[0] >= len(to_hash):
                                return
                            rel, remote_path = to_hash[index[0]]
                            index[0] += 1
                        _set(currentFile=rel, message="Hashing %s" % rel)

                        def on_bytes(count, rel=rel):
                            nonlocal bytes_done
                            with agg_lock:
                                bytes_done += count
                                value = bytes_done
                            _set(bytesDone=value, currentFile=rel)

                        try:
                            local_hash = _sha256_local(os.path.join(local_dir, *rel.split("/")))
                            remote_hash = client.stream_sha256(
                                remote_path, progress=on_bytes,
                                should_cancel=lambda: _cancelled() or abort.is_set(),
                            )
                        except _Cancelled:
                            raise
                        except Exception:
                            if abort.is_set() or _cancelled():
                                return
                            raise
                        if _cancelled():
                            raise _Cancelled()
                        with agg_lock:
                            done += 1
                            if local_hash != remote_hash:
                                other_mismatch += 1
                                _row(
                                    mismatches, rel, "hash",
                                    "SHA-256 differs: PC %s, PS5 %s" % (local_hash[:16], remote_hash[:16]),
                                    {"pcHash": local_hash, "ps5Hash": remote_hash},
                                )
                            else:
                                matches += 1
                            snap_done, snap_bytes = done, bytes_done
                        _set(done=snap_done, bytesDone=snap_bytes)
            except _Cancelled:
                cancelled_flag.set()
            except Exception as exc:
                if not _cancelled() and not abort.is_set():
                    with agg_lock:
                        errors.append(exc)
                abort.set()

        if to_hash and not _cancelled():
            workers = [
                threading.Thread(target=hash_worker, daemon=True)
                for _ in range(min(HASH_WORKERS, len(to_hash)))
            ]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join()
        if _cancelled() or cancelled_flag.is_set():
            raise _Cancelled()
        if errors:
            raise errors[0]

        for rel in sorted(remote):
            if rel not in local:
                extra_count += 1
                done_checked += 1
                _row(mismatches, rel, "extra_on_ps5", "on the PS5 copy, not on this PC")

        mismatch_count = other_mismatch + missing + extra_count
        result = {
            "folder": folder, "pcPath": local_dir, "ps5Path": remote_root, "mount": found_mount,
            "pcFiles": len(local), "ps5Files": len(remote), "matches": matches,
            "mismatches": mismatch_count, "missingOnPs5": missing, "extraOnPs5": extra_count,
            "otherMismatches": other_mismatch, "hashSkipped": 0,
            "mismatchRows": mismatches, "skippedRows": [],
            "ok": mismatch_count == 0,
        }
        if mismatch_count == 0:
            message = "The PC dump matches the PS5 copy: %d file%s, all hashes match (%s)." % (
                len(local), "" if len(local) == 1 else "s", _fmt(sum(local.values()))
            )
        else:
            bits = []
            if other_mismatch:
                bits.append("%d file%s %s" % (
                    other_mismatch, "" if other_mismatch == 1 else "s",
                    "differs" if other_mismatch == 1 else "differ",
                ))
            if missing:
                bits.append("%d missing on the PS5" % missing)
            if extra_count:
                bits.append("%d extra on the PS5" % extra_count)
            if len(mismatches) >= MAX_ROWS:
                bits.append("first %d problem rows shown" % MAX_ROWS)
            message = "The copy does not fully match: " + ", ".join(bits) + "."
        _set(
            state="done", active=False, finished=time.time(), currentFile="", matches=matches,
            mismatchCount=mismatch_count, missingOnPs5=missing, extraOnPs5=extra_count,
            hashSkipped=0, mismatches=mismatches, skipped=[],
            result=result, message=message, done=total,
        )
    except _Cancelled:
        _set(state="cancelled", active=False, finished=time.time(), currentFile="", message="Compare stopped. No files were changed.")
    except Exception as exc:
        with _lock:
            cancelled = bool(_state["cancel"])
        if cancelled:
            _set(state="cancelled", active=False, finished=time.time(), currentFile="", message="Compare stopped. No files were changed.")
        else:
            _set(state="error", active=False, finished=time.time(), error=str(exc), currentFile="", message="Compare failed: %s" % exc)


def start(cfg, folder, mount=""):
    """Start a background compare of data/dumps/<folder> with its copy on the PS5."""
    global _thread
    cfg = cfg or {}
    if not str(cfg.get("host") or "").strip():
        raise DumpCompareError("No PS5 address is set. Open Settings and enter the IP address of your console.")
    try:
        folder = dumper.safe_folder(str(folder or "").strip())
        mount = str(mount or "").strip()
        if mount:
            mount = dumper.safe_mount(mount)
        local_dir = dumper.local_dump_dir(folder)
    except dumper.DumperError as exc:
        raise DumpCompareError(str(exc))
    if not os.path.isdir(local_dir):
        raise DumpCompareError("The dump folder %s is not on this PC." % folder)
    with _lock:
        if _state["state"] in ("starting", "running"):
            raise DumpCompareError("A compare is already running for %s. Wait for it or stop it first." % (_state["folder"] or "a dump"))
        _state.update({
            "active": True, "state": "starting", "message": "Starting the compare...", "folder": folder,
            "mount": "", "remote": "", "total": 0, "done": 0, "bytesTotal": 0, "bytesDone": 0,
            "currentFile": "", "matches": 0, "mismatchCount": 0, "missingOnPs5": 0, "extraOnPs5": 0,
            "hashSkipped": 0, "mismatches": [], "skipped": [], "result": None, "error": "",
            "cancel": False, "started": time.time(), "finished": 0.0,
        })
    _thread = threading.Thread(target=_worker, args=(cfg, folder, mount), daemon=True)
    _thread.start()
    return status()
