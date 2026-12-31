"""Read-only storage overview: PS5 free space and PC backup sizes.

No file is written or deleted here. The snapshot is kept in memory for 60 s
per console address. Console free space comes from the shsrv `df` command when
the shell server answers. The folder sizes under `/data` come from FTP. PC
sizes come from the data folders on this computer.
"""

import os
import shutil
import threading
import time

from ps5link import ftpclient, settings, shell

CACHE_SECONDS = 60.0
FOLDER_CAP = 500
SIZE_LIMIT = 40
WALK_ENTRY_LIMIT = 4000
PC_WALK_SECONDS = 3.0

_cache = {"key": "", "time": 0.0, "data": None}
_cache_lock = threading.Lock()


class StorageError(Exception):
    pass


def reset_cache():
    with _cache_lock:
        _cache.update({"key": "", "time": 0.0, "data": None})


def _parse_data_df(text):
    """Read the `/data` row from shsrv `df` output.

    Returns {total, used, avail} in bytes, or None when no row is found.
    """
    for line in str(text or "").splitlines():
        parts = line.split()
        if len(parts) < 6 or parts[0] == "Filesystem":
            continue
        if parts[-1] != "/data":
            continue
        try:
            from ps5link.usbcopy import _size_bytes
        except Exception:
            return None
        total = _size_bytes(parts[1])
        used = _size_bytes(parts[2])
        avail = _size_bytes(parts[3])
        if total is None or avail is None:
            continue
        return {"total": total, "used": int(used or 0), "avail": avail}
    return None


def _console_space(cfg):
    row = {"reachable": False, "freeBytes": 0, "usedBytes": 0, "totalBytes": 0,
           "source": "", "error": ""}
    try:
        text = shell.run(cfg, "df")
    except Exception as exc:
        row["error"] = (
            "Free space is not known: the shell server (shsrv) on the PS5 did not answer. "
            "Turn on shsrv or check the shell port, then refresh."
        )
        row["detail"] = str(exc)[:160]
        return row
    data = _parse_data_df(text)
    if not data:
        row["error"] = (
            "Free space is not known: the shell server (shsrv) on the PS5 gave no "
            "/data free-space data. Check that shsrv is on, then refresh."
        )
        return row
    row.update({
        "reachable": True, "freeBytes": int(data["avail"]), "usedBytes": int(data["used"]),
        "totalBytes": int(data["total"]), "source": "df", "error": "",
    })
    return row


def _dir_stats(client, path, deadline):
    """Sum files and bytes under one FTP folder. Stops at the time/entry cap."""
    files = 0
    total = 0
    seen = 0
    capped = False
    stack = [path]
    while stack:
        if time.monotonic() > deadline or seen >= WALK_ENTRY_LIMIT:
            capped = True
            break
        current = stack.pop()
        try:
            entries = client.listdir(current)
        except ftpclient.FTPError:
            capped = True
            continue
        for entry in entries:
            seen += 1
            if entry.get("dir"):
                stack.append(entry.get("path") or current.rstrip("/") + "/" + entry.get("name", ""))
            else:
                files += 1
                total += int(entry.get("size") or 0)
    return files, total, capped


def _ps5_folders(cfg):
    out = {"folders": [], "truncated": False, "error": ""}
    deadline = time.monotonic() + PC_WALK_SECONDS
    try:
        with ftpclient.PS5FTP(cfg) as client:
            entries = client.listdir("/data")
            if len(entries) > FOLDER_CAP:
                entries = entries[:FOLDER_CAP]
                out["truncated"] = True
            measured = 0
            for entry in entries:
                path = entry.get("path") or "/data/" + str(entry.get("name") or "")
                item = {"path": path, "files": None, "bytes": None, "note": ""}
                if not entry.get("dir"):
                    item["files"] = 1
                    item["bytes"] = int(entry.get("size") or 0)
                    item["note"] = "file"
                elif measured >= SIZE_LIMIT:
                    item["note"] = "not measured"
                elif time.monotonic() > deadline:
                    item["note"] = "not measured"
                else:
                    files, total, capped = _dir_stats(client, path, deadline)
                    item["files"] = files
                    item["bytes"] = total
                    item["note"] = "size capped" if capped else "measured"
                    measured += 1
                out["folders"].append(item)
    except ftpclient.FTPError as exc:
        out["error"] = "Could not list /data over FTP: %s" % (str(exc)[:160] or "no answer")
    except Exception as exc:
        out["error"] = "Could not list /data over FTP: %s" % (str(exc)[:160] or "no answer")
    out["folders"].sort(
        key=lambda i: (i.get("bytes") is None, -(i.get("bytes") or 0), i.get("path", "").lower())
    )
    return out


def _tree_size(root, deadline):
    files = 0
    total = 0
    complete = True
    if not root or not os.path.isdir(root):
        return files, total, complete
    for current, dirs, names in os.walk(root, followlinks=False):
        if time.monotonic() > deadline:
            complete = False
            break
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(current, d))]
        for name in names:
            path = os.path.join(current, name)
            try:
                if os.path.islink(path):
                    continue
                total += os.path.getsize(path)
                files += 1
            except OSError:
                continue
    return files, total, complete


def _pc_sizes():
    data = settings.DATA_DIR
    try:
        usage = shutil.disk_usage(data)
        disk_free, disk_total = int(usage.free), int(usage.total)
    except OSError:
        disk_free, disk_total = 0, 0
    deadline = time.monotonic() + PC_WALK_SECONDS
    partial = False
    sizes = {}
    folders = {
        "data": data,
        "backups": settings.BACKUP_DIR,
        "saves": settings.SAVES_DIR,
        "dumps": settings.DUMPS_DIR,
        "logs": settings.LOGS_DIR,
        "trophies": os.path.join(settings.BACKUP_DIR, "trophies"),
    }
    for key, folder in folders.items():
        files, total, complete = _tree_size(folder, deadline)
        if not complete:
            partial = True
        sizes[key] = total
    return {
        "dataBytes": sizes["data"],
        "backupsBytes": sizes["backups"],
        "savesBytes": sizes["saves"],
        "trophiesBytes": sizes["trophies"],
        "dumpsBytes": sizes["dumps"],
        "logsBytes": sizes["logs"],
        "freeBytes": disk_free,
        "totalBytes": disk_total,
        "diskFreeBytes": disk_free,
        "diskTotalBytes": disk_total,
        "totalPcBackupsBytes": sizes["backups"] + sizes["saves"] + sizes["dumps"],
        "partial": partial,
    }


def _build(cfg):
    console = _console_space(cfg)
    folders = _ps5_folders(cfg)
    pc = _pc_sizes()
    return {
        "ok": True,
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "console": console,
        "ps5Folders": folders["folders"],
        "ps5FoldersTruncated": folders["truncated"],
        "ps5FoldersError": folders["error"],
        "pc": pc,
        "totalPcBackupsBytes": pc["totalPcBackupsBytes"],
    }


def overview(cfg, refresh=False):
    """Return the read-only storage snapshot (cached 60 s per console)."""
    cfg = dict(cfg or {})
    host = str(cfg.get("host") or "").strip()
    if not host:
        raise StorageError("No PS5 address is set. Open Settings and enter the IP address of your console.")
    key = "%s:%s" % (host, int(cfg.get("ftp_port") or 2121))
    now = time.monotonic()
    with _cache_lock:
        if (not refresh and _cache["data"] is not None and _cache["key"] == key
                and now - _cache["time"] < CACHE_SECONDS):
            data = dict(_cache["data"])
            data["cached"] = True
            return data
    data = _build(cfg)
    data["cached"] = False
    with _cache_lock:
        _cache.update({"key": key, "time": now, "data": dict(data)})
    return data
