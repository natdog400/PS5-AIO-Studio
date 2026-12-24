"""Copy small files between this PC, the PS5 and a USB drive over FTP.

Files go through this PC: the helper reads a file over FTP, keeps it in a
temp folder under data/tmp, writes it to the other side, checks the size, and
removes the temp copy. Nothing is deleted on the PS5 or on the USB drive.
USB targets live in /mnt/usbN/ps5-aio-studio/<kind>/; USB files copied back
go to data/usb/<usbN>/<kind>/.
"""

import os
import posixpath
import re
import shutil
import uuid

from . import ftpclient, settings, shell

MOUNT_RE = re.compile(r"^/mnt/usb[0-7]$")
USER_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
TITLE_RE = re.compile(r"^[A-Z]{4}\d{5}$")
USB_ROOT = "ps5-aio-studio"
MAX_FILE = 64 * 1024 * 1024
MAX_TOTAL = 256 * 1024 * 1024
MAX_FILES = 400

# kind -> (PS5 folder, folder name on the USB drive)
KINDS = {
    "payloads": ("/data/nexHEN/payloads", "payloads"),
    "screenshots": ("/user/av_contents/photo", "screenshots"),
    "clips": ("/user/av_contents/video", "clips"),
    "pkgs": ("/data/nexHEN/pkgs", "pkgs"),
}
FROM_USB_KINDS = {"payloads": "payloads", "screenshots": "screenshots", "clips": "clips", "pkgs": "pkgs", "saves": "saves"}


class UsbCopyError(Exception):
    pass


def _fmt(size):
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return ("%d B" % value) if unit == "B" else ("%.1f %s" % (value, unit))
        value /= 1024
    return "%d B" % size


def _size_bytes(text):
    match = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([BKMGTP]?)i?B?\s*$", str(text or ""), re.I)
    if not match:
        return None
    value = float(match.group(1))
    power = {"": 0, "B": 0, "K": 1, "M": 2, "G": 3, "T": 4, "P": 5}[match.group(2).upper()]
    return int(value * (1024 ** power))


def parse_df(text):
    """Read df output into {mount: {total, used, avail, capacity}} in bytes."""
    out = {}
    for line in str(text or "").splitlines():
        parts = line.split()
        if len(parts) < 6 or parts[0] == "Filesystem":
            continue
        mount = parts[-1]
        if not (mount.startswith("/mnt/") or mount == "/data"):
            continue
        total, used, avail = _size_bytes(parts[1]), _size_bytes(parts[2]), _size_bytes(parts[3])
        if total is None or avail is None:
            continue
        out[mount] = {
            "total": total, "used": int(used or 0), "avail": avail,
            "capacity": parts[4],
        }
    return out


def _check_host(cfg):
    if not str(cfg.get("host") or "").strip():
        raise UsbCopyError("No PS5 address is set. Open Settings and enter the IP address of your console.")


def _check_mount(mount):
    mount = str(mount or "").strip()
    if not MOUNT_RE.match(mount):
        raise UsbCopyError("Pick a USB drive on the PS5 (usb0 to usb7).")
    return mount


def _safe_name(name):
    name = str(name or "").strip()
    if not name or name in (".", "..") or "/" in name or "\\" in name or "\x00" in name or ":" in name:
        raise UsbCopyError("A file or folder name is not safe to copy: %r" % name)
    return name


def _files_under(client, root):
    """Return [(remote_path, rel_path, size)] with rel_path relative to root."""
    out = []

    def walk(folder, rel, depth):
        for entry in client.listdir(folder):
            name = _safe_name(entry.get("name"))
            child_rel = posixpath.join(rel, name) if rel else name
            if entry.get("dir"):
                if depth < 6:
                    walk(entry["path"], child_rel, depth + 1)
            else:
                out.append((entry["path"], child_rel, int(entry.get("size") or 0)))
                if len(out) >= MAX_FILES:
                    return

    walk(root, "", 0)
    return out[:MAX_FILES]


def _remote_size(client, path):
    parent, name = posixpath.split(path)
    try:
        for entry in client.listdir(parent):
            if entry.get("name") == name and not entry.get("dir"):
                return int(entry.get("size") or 0)
    except ftpclient.FTPError:
        return None
    return None


def list_drives(cfg):
    _check_host(cfg)
    df = {}
    try:
        df = parse_df(shell.run(cfg, "df"))
    except Exception:
        df = {}
    drives = []
    with ftpclient.PS5FTP(cfg) as client:
        mounts = sorted(m for m in df if MOUNT_RE.match(m)) if df else ["/mnt/usb%d" % i for i in range(8)]
        for mount in mounts:
            try:
                client.listdir(mount)
            except ftpclient.FTPError:
                continue
            info = df.get(mount) or {}
            known = bool(info)
            drives.append({
                "mount": mount, "name": posixpath.basename(mount),
                "total": int(info.get("total") or 0), "free": int(info.get("avail") or 0),
                "used": int(info.get("used") or 0), "capacity": str(info.get("capacity") or ""),
                "space_known": known,
            })
    return {"drives": drives, "shsrv": bool(df)}


def _copy_remote(client, source_root, target_root, temp_dir):
    try:
        files = _files_under(client, source_root)
    except ftpclient.FTPError:
        raise UsbCopyError("No files were found in %s." % source_root)
    if not files:
        raise UsbCopyError("No files were found in %s." % source_root)
    if len(files) >= MAX_FILES:
        raise UsbCopyError("That folder has more than %d files. Use the Files page for a big folder copy." % MAX_FILES)
    copied, skipped = [], []
    total = 0
    client.makedirs(target_root)
    for remote_path, rel, size in files:
        if size > MAX_FILE:
            skipped.append({"name": rel, "size": size, "reason": "larger than %s" % _fmt(MAX_FILE)})
            continue
        if total + size > MAX_TOTAL:
            skipped.append({"name": rel, "size": size, "reason": "over the %s job limit" % _fmt(MAX_TOTAL)})
            continue
        local = os.path.join(temp_dir, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(local), exist_ok=True)
        client.download(remote_path, local)
        if os.path.getsize(local) != size:
            raise UsbCopyError("The download of %s did not have the expected size. Nothing more was copied." % rel)
        target = posixpath.join(target_root, rel)
        client.upload(local, target, ensure_parent=True)
        got = _remote_size(client, target)
        if got is not None and got != size:
            raise UsbCopyError("The copy of %s on the target has the wrong size (%s, expected %s)." % (rel, got, size))
        copied.append({"name": rel, "size": size})
        total += size
    if not copied:
        raise UsbCopyError("No files were copied: every file is over the size limit. Skipped: %d." % len(skipped))
    return copied, skipped, total


def _upload_pc_library(client, target_root, temp_dir):
    settings.ensure_dirs()
    names = sorted(name for name in os.listdir(settings.LIB_DIR) if os.path.isfile(os.path.join(settings.LIB_DIR, name)))
    if not names:
        raise UsbCopyError("The payload library on this PC is empty.")
    copied, skipped, total = [], [], 0
    client.makedirs(target_root)
    for name in names:
        _safe_name(name)
        path = os.path.join(settings.LIB_DIR, name)
        size = os.path.getsize(path)
        if size > MAX_FILE:
            skipped.append({"name": name, "size": size, "reason": "larger than %s" % _fmt(MAX_FILE)})
            continue
        if total + size > MAX_TOTAL:
            skipped.append({"name": name, "size": size, "reason": "over the %s job limit" % _fmt(MAX_TOTAL)})
            continue
        target = posixpath.join(target_root, name)
        client.upload(path, target, ensure_parent=True)
        got = _remote_size(client, target)
        if got is not None and got != size:
            raise UsbCopyError("The copy of %s on the USB drive has the wrong size (%s, expected %s)." % (name, got, size))
        copied.append({"name": name, "size": size})
        total += size
    if not copied:
        raise UsbCopyError("No files were copied: every file is over the size limit. Skipped: %d." % len(skipped))
    return copied, skipped, total


def _download_to_pc(client, source_root, target_root, temp_dir, rel_root=""):
    if rel_root:
        source_root = posixpath.join(source_root, rel_root)
    try:
        files = _files_under(client, source_root)
    except ftpclient.FTPError:
        raise UsbCopyError("No files were found on the USB drive in %s." % source_root)
    if not files:
        raise UsbCopyError("No files were found on the USB drive in %s." % source_root)
    if len(files) >= MAX_FILES:
        raise UsbCopyError("That folder has more than %d files. Use the Files page for a big folder copy." % MAX_FILES)
    copied, skipped, total = [], [], 0
    for remote_path, rel, size in files:
        if size > MAX_FILE:
            skipped.append({"name": rel, "size": size, "reason": "larger than %s" % _fmt(MAX_FILE)})
            continue
        if total + size > MAX_TOTAL:
            skipped.append({"name": rel, "size": size, "reason": "over the %s job limit" % _fmt(MAX_TOTAL)})
            continue
        local = os.path.join(target_root, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(local), exist_ok=True)
        client.download(remote_path, local)
        if os.path.getsize(local) != size:
            raise UsbCopyError("The copy of %s from the USB drive has the wrong size." % rel)
        copied.append({"name": rel, "size": size})
        total += size
    if not copied:
        raise UsbCopyError("No files were copied: every file is over the size limit. Skipped: %d." % len(skipped))
    return copied, skipped, total


def copy(cfg, body):
    """Run one USB copy job. body: {mount, direction, kind, user?, platform?, titleId?}."""
    _check_host(cfg)
    mount = _check_mount(body.get("mount"))
    direction = str(body.get("direction") or "").strip().lower()
    kind = str(body.get("kind") or "").strip().lower()
    settings.ensure_dirs()
    temp_dir = os.path.join(settings.TMP_DIR, "usb-" + uuid.uuid4().hex[:10])
    os.makedirs(temp_dir, exist_ok=True)
    try:
        with ftpclient.PS5FTP(cfg) as client:
            try:
                client.listdir(mount)
            except ftpclient.FTPError:
                raise UsbCopyError("The USB drive %s is not mounted on the PS5 now." % mount)
            if direction == "to_usb":
                if kind == "pc_payloads":
                    target_root = posixpath.join(mount, USB_ROOT, "payloads")
                    copied, skipped, total = _upload_pc_library(client, target_root, temp_dir)
                    target_label = target_root
                elif kind == "payloads":
                    source, folder = KINDS["payloads"]
                    target_root = posixpath.join(mount, USB_ROOT, folder)
                    copied, skipped, total = _copy_remote(client, source, target_root, temp_dir)
                    target_label = target_root
                elif kind in ("screenshots", "clips", "pkgs"):
                    source, folder = KINDS[kind]
                    target_root = posixpath.join(mount, USB_ROOT, folder)
                    copied, skipped, total = _copy_remote(client, source, target_root, temp_dir)
                    target_label = target_root
                elif kind == "saves":
                    user = str(body.get("user") or "").strip()
                    platform = str(body.get("platform") or "ps5").strip().lower()
                    title_id = str(body.get("titleId") or "").strip()
                    if not USER_RE.match(user):
                        raise UsbCopyError("The console user is not valid.")
                    if platform not in ("ps5", "ps4"):
                        raise UsbCopyError("The save platform is not valid.")
                    if not TITLE_RE.match(title_id):
                        raise UsbCopyError("The save title ID is not valid.")
                    sub = "savedata_prospero" if platform == "ps5" else "savedata"
                    source = posixpath.join("/user/home", user, sub, title_id)
                    target_root = posixpath.join(mount, USB_ROOT, "saves", user, platform, title_id)
                    copied, skipped, total = _copy_remote(client, source, target_root, temp_dir)
                    target_label = target_root
                else:
                    raise UsbCopyError("Pick what to copy to the USB drive.")
                message = "Copied %d file%s (%s) to %s on the USB drive." % (
                    len(copied), "" if len(copied) == 1 else "s", _fmt(total), target_label
                )
                if skipped:
                    message += " Skipped %d large file%s." % (len(skipped), "" if len(skipped) == 1 else "s")
                return {
                    "ok": True, "direction": direction, "kind": kind, "mount": mount,
                    "target": target_label, "copied": copied, "skipped": skipped,
                    "files": len(copied), "bytes": total, "message": message,
                }
            if direction == "from_usb":
                folder = FROM_USB_KINDS.get(kind)
                if not folder:
                    raise UsbCopyError("Pick what to copy from the USB drive.")
                source_root = posixpath.join(mount, USB_ROOT, folder)
                drive_name = posixpath.basename(mount)
                target_root = os.path.join(settings.DATA_DIR, "usb", drive_name, folder)
                copied, skipped, total = _download_to_pc(client, source_root, target_root, temp_dir)
                rel_target = "data/usb/%s/%s" % (drive_name, folder)
                message = "Copied %d file%s (%s) from the USB drive to %s on this PC." % (
                    len(copied), "" if len(copied) == 1 else "s", _fmt(total), rel_target
                )
                if skipped:
                    message += " Skipped %d large file%s." % (len(skipped), "" if len(skipped) == 1 else "s")
                return {
                    "ok": True, "direction": direction, "kind": kind, "mount": mount,
                    "target": rel_target, "copied": copied, "skipped": skipped,
                    "files": len(copied), "bytes": total, "message": message,
                }
            raise UsbCopyError("Pick a copy direction.")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
