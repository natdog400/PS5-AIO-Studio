"""Read trophy folders from the PS5 over FTP and back them up to this PC.

PS5 trophies live in /user/home/<user id>/trophy2/<folder> and PS4 trophies in
/user/home/<user id>/trophy/<folder>. The files are read-only here: this module
lists them and copies them to data/backups/trophies/<user>/<platform>/<folder>.
It never writes to the PS5.
"""

import os
import posixpath
import re
import shutil

from . import ftpclient, settings

HOME_ROOT = "/user/home"
PLATFORMS = (("ps5", "trophy2"), ("ps4", "trophy"))
USER_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
NO_HOST_MESSAGE = "No PS5 address is set. Open Settings and enter the IP address of your PS5."


class TrophiesError(Exception):
    pass


# -- helpers ------------------------------------------------------------------

def _fmt(size):
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return ("%d B" % value) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024
    return "%d B" % size


def _backup_root():
    return os.path.join(settings.BACKUP_DIR, "trophies")


def _check_id(value, what):
    name = str(value or "").strip()
    if not name or name in (".", "..") or not NAME_RE.match(name):
        raise TrophiesError("The trophy %s is not valid." % what)
    return name


def _check_parts(user, platform, folder):
    user = _check_id(user, "user")
    platform = str(platform or "").strip().lower()
    if platform not in ("ps5", "ps4"):
        raise TrophiesError("The trophy platform is not valid.")
    folder = _check_id(folder, "folder")
    return user, platform, folder


def _safe_name(entry):
    name = str(entry.get("name") or "")
    if not name or name in (".", "..") or "/" in name or "\\" in name or "\x00" in name:
        raise TrophiesError("The trophy folder has an unsafe file name.")
    return name


def _remote_root(user, platform):
    sub = "trophy2" if platform == "ps5" else "trophy"
    return posixpath.join(HOME_ROOT, user, sub)


def _count_tree(client, remote):
    """Count files and bytes under a trophy folder and return the newest file time."""
    files, size, modified = 0, 0, ""
    stack = [remote]
    while stack:
        path = stack.pop()
        for entry in client.listdir(path):
            if entry.get("dir"):
                stack.append(entry["path"])
            else:
                _safe_name(entry)
                files += 1
                size += int(entry.get("size") or 0)
                stamp = str(entry.get("modified") or "")
                if stamp > modified:
                    modified = stamp
    return files, size, modified


def _discover(client, user_filter="", platform_filter=""):
    """Find trophy folders on the PS5 from an open FTP connection."""
    try:
        entries = client.listdir(HOME_ROOT)
    except ftpclient.FTPError as exc:
        raise TrophiesError(str(exc)) from exc
    out = []
    for entry in entries:
        if not entry.get("dir"):
            continue
        user = str(entry.get("name") or "")
        if not user or not USER_RE.match(user):
            continue
        if user_filter and user != user_filter:
            continue
        for platform, _sub in PLATFORMS:
            if platform_filter and platform != platform_filter:
                continue
            root = _remote_root(user, platform)
            try:
                items = client.listdir(root)
            except ftpclient.FTPError:
                continue
            for item in items:
                if not item.get("dir"):
                    continue
                try:
                    folder = _safe_name(item)
                except TrophiesError:
                    continue
                out.append({
                    "user": user, "platform": platform, "root": root,
                    "id": folder, "remote": item["path"],
                    "modified": str(item.get("modified") or ""),
                })
    out.sort(key=lambda item: (item["user"], 0 if item["platform"] == "ps5" else 1, item["id"].lower()))
    return out


# -- public: scan -------------------------------------------------------------

def scan(cfg):
    """List the trophy folders on the PS5. Read-only."""
    cfg = dict(cfg or {})
    if not str(cfg.get("host") or "").strip():
        raise TrophiesError(NO_HOST_MESSAGE)
    try:
        with ftpclient.PS5FTP(cfg) as client:
            found = _discover(client)
            users = []
            by_key = {}
            for item in found:
                key = (item["user"], item["platform"])
                if key not in by_key:
                    bucket = {
                        "user": item["user"], "platform": item["platform"], "root": item["root"],
                        "trophies": [], "size": 0,
                    }
                    by_key[key] = bucket
                    users.append(bucket)
                try:
                    files, size, newest = _count_tree(client, item["remote"])
                except ftpclient.FTPError as exc:
                    raise TrophiesError(str(exc)) from exc
                by_key[key]["trophies"].append({
                    "id": item["id"], "files": files, "size": size,
                    "modified": item["modified"] or newest,
                })
                by_key[key]["size"] += size
    except TrophiesError:
        raise
    except ftpclient.FTPError as exc:
        raise TrophiesError(str(exc)) from exc
    return {"ok": True, "users": users}


# -- public: backup -----------------------------------------------------------

def _list_files(client, remote, rel=""):
    """Return [(relative posix path, remote path, size)] for every file, sorted."""
    out = []
    for entry in sorted(client.listdir(remote), key=lambda item: str(item.get("name") or "")):
        try:
            name = _safe_name(entry)
        except TrophiesError:
            continue
        if entry.get("dir"):
            out.extend(_list_files(client, entry["path"], posixpath.join(rel, name) if rel else name))
        else:
            out.append((posixpath.join(rel, name) if rel else name, entry["path"], int(entry.get("size") or 0)))
    return out


def _backup_folder(client, item):
    """Copy one trophy folder to this PC. Returns (copied, skipped, bytes, failed, folder)."""
    user, platform, folder = item["user"], item["platform"], item["id"]
    dest = os.path.join(_backup_root(), user, platform, folder)
    created = not os.path.isdir(dest)
    copied = skipped = 0
    size = 0
    failed = []
    try:
        files = _list_files(client, item["remote"])
    except ftpclient.FTPError as exc:
        files = []
        failed.append({
            "user": user, "platform": platform, "id": folder, "file": "",
            "error": str(exc),
        })
    for rel, remote, remote_size in files:
        parts = rel.split("/")
        if any(part in ("", ".", "..") for part in parts):
            failed.append({
                "user": user, "platform": platform, "id": folder, "file": rel,
                "error": "Unsafe file name in the trophy folder.",
            })
            continue
        target = os.path.join(dest, *parts)
        if os.path.isfile(target):
            try:
                if os.path.getsize(target) == remote_size:
                    skipped += 1
                    size += remote_size
                    continue
            except OSError:
                pass
        part = target + ".part"
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            client.download(remote, part)
            got = os.path.getsize(part)
            if got != remote_size:
                raise TrophiesError(
                    "Size check failed for %s: the PS5 has %d bytes, the PC got %d." % (rel, remote_size, got)
                )
            os.replace(part, target)
        except Exception as exc:
            try:
                os.remove(part)
            except OSError:
                pass
            failed.append({
                "user": user, "platform": platform, "id": folder, "file": rel,
                "error": str(exc),
            })
            continue
        copied += 1
        size += remote_size
    info = {"user": user, "platform": platform, "id": folder, "files": len(files), "size": size, "created": created}
    return copied, skipped, size, failed, info


def backup(cfg, user="", platform=""):
    """Back up the trophy folders on the PS5 to data/backups/trophies. Read-only on the PS5."""
    cfg = dict(cfg or {})
    if not str(cfg.get("host") or "").strip():
        raise TrophiesError(NO_HOST_MESSAGE)
    user_filter = str(user or "").strip()
    platform_filter = str(platform or "").strip().lower()
    if user_filter:
        user_filter = _check_id(user_filter, "user")
    if platform_filter and platform_filter not in ("ps5", "ps4"):
        raise TrophiesError("The trophy platform is not valid.")
    copied = skipped = 0
    total_bytes = 0
    failed = []
    folders = []
    try:
        with ftpclient.PS5FTP(cfg) as client:
            found = _discover(client, user_filter, platform_filter)
            for item in found:
                c, s, size, fails, info = _backup_folder(client, item)
                copied += c
                skipped += s
                total_bytes += size
                failed.extend(fails)
                folders.append(info)
    except TrophiesError:
        raise
    except ftpclient.FTPError as exc:
        raise TrophiesError(str(exc)) from exc
    if not folders:
        message = "No trophy folders were found on the PS5."
    elif copied == 0 and skipped == 0 and failed:
        message = "No trophy files were copied. %d file(s) failed." % len(failed)
    else:
        message = "Backed up %d trophy folder%s (%d files, %s) to this PC." % (
            len(folders), "" if len(folders) == 1 else "s", copied + skipped, _fmt(total_bytes),
        )
        if copied == 0 and skipped:
            message = "Trophy folders are already up to date on this PC (%d files, %s)." % (skipped, _fmt(total_bytes))
        elif skipped:
            message += " %d file(s) were already up to date." % skipped
    if failed:
        names = "; ".join("%s %s: %s" % (item["id"], item["file"] or "folder", item["error"]) for item in failed[:3])
        if len(failed) > 3:
            names += "; and %d more" % (len(failed) - 3)
        message += " %d file(s) failed: %s." % (len(failed), names)
    return {
        "ok": True, "copied": copied, "skipped": skipped, "failed": failed,
        "files": copied + skipped, "bytes": total_bytes, "folders": folders, "message": message,
    }


# -- public: PC copies --------------------------------------------------------

def backups():
    """List the trophy backups on this PC."""
    root = _backup_root()
    out = []
    if not os.path.isdir(root):
        return {"ok": True, "folders": []}
    for user in sorted(os.listdir(root), key=str.lower):
        user_dir = os.path.join(root, user)
        if not os.path.isdir(user_dir):
            continue
        for platform in sorted(os.listdir(user_dir), key=lambda p: (0 if p == "ps5" else 1, p.lower())):
            plat_dir = os.path.join(user_dir, platform)
            if not os.path.isdir(plat_dir):
                continue
            for folder in sorted(os.listdir(plat_dir), key=str.lower):
                path = os.path.join(plat_dir, folder)
                if not os.path.isdir(path):
                    continue
                files, size = 0, 0
                for current, _dirs, names in os.walk(path):
                    for name in names:
                        files += 1
                        try:
                            size += os.path.getsize(os.path.join(current, name))
                        except OSError:
                            pass
                out.append({
                    "user": user, "platform": platform, "id": folder,
                    "files": files, "size": size, "path": path,
                })
    return {"ok": True, "folders": out}


def delete_backup(user, platform, id):
    """Delete one trophy backup folder on this PC. The PS5 is not touched."""
    user, platform, folder = _check_parts(user, platform, id)
    root = os.path.realpath(_backup_root())
    target = os.path.realpath(os.path.join(root, user, platform, folder))
    if not target.startswith(root + os.sep) or not os.path.isdir(target):
        raise TrophiesError("Trophy backup %s for %s (%s) was not found on this PC." % (folder, user, platform))
    try:
        shutil.rmtree(target)
    except OSError as exc:
        raise TrophiesError("Cannot delete the trophy backup: %s" % exc) from exc
    return {
        "ok": True,
        "message": "Deleted trophy backup %s for %s (%s) from this PC. The PS5 was not changed." % (
            folder, user, "PS5" if platform == "ps5" else "PS4",
        ),
    }
