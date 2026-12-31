"""Copy files between this PC, the PS5 and a USB drive over FTP.

Files go through this PC: the helper reads a file over FTP, keeps it in a
temp folder under data/tmp, writes it to the other side, checks the size, and
removes the temp copy. Nothing is deleted on the PS5 or on the USB drive,
except an older file that a new copy with the same name and a different size
replaces. A file that is already on the target with the same size is skipped,
so a stopped copy continues when you start it again. Free space is checked
before the copy starts: the USB drive space when the PS5 shell server (shsrv)
answers, and the PC space always.
USB targets live in /mnt/usbN/ps5-aio-studio/<kind>/; USB files copied back
go to data/usb/<usbN>/<kind>/.
Old .part files under /mnt/usbN/ps5-aio-studio on the USB drive, left by a
closed app, are removed when a copy job starts. Files copied from the USB
drive download to a hidden .ps5aio-<id>.part name first, so a real file named
*.part is not touched by the start cleanup.

The Files page runs a copy as a background job with progress and a Stop
button. copy() runs the same work now and returns the result.
"""

import os
import posixpath
import re
import shutil
import threading
import time
import uuid

from . import ftpclient, settings, shell

MOUNT_RE = re.compile(r"^/mnt/usb[0-7]$")
USER_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
TITLE_RE = re.compile(r"^[A-Z]{4}\d{5}$")
USB_ROOT = "ps5-aio-studio"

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


class _Cancelled(Exception):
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
    if not str((cfg or {}).get("host") or "").strip():
        raise UsbCopyError("No PS5 address is set. Open Settings and enter the IP address of your console.")


def _check_mount(mount):
    mount = str(mount or "").strip()
    if not MOUNT_RE.match(mount):
        raise UsbCopyError("Pick a USB drive on the PS5 (usb0 to usb7).")
    return mount


def _check_mounted(cfg, client, mount):
    """Stop before any write when `df` shows the USB drive is not mounted.

    When shsrv does not answer, the mount folder must still exist on the PS5.
    """
    try:
        info = parse_df(shell.run(cfg, "df"))
    except Exception:
        info = {}
    if info:
        if mount not in info:
            raise UsbCopyError(
                "The USB drive %s is not mounted on the PS5 now. Connect a USB drive and pick it in the list again. Nothing was copied."
                % mount
            )
        return
    try:
        client.listdir(mount)
    except ftpclient.FTPError:
        raise UsbCopyError(
            "The USB drive %s is not mounted on the PS5 now. Connect a USB drive and pick it in the list again. Nothing was copied."
            % mount
        )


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

    walk(root, "", 0)
    return out


def _remote_size(client, path):
    parent, name = posixpath.split(path)
    try:
        for entry in client.listdir(parent):
            if entry.get("name") == name and not entry.get("dir"):
                return int(entry.get("size") or 0)
    except ftpclient.FTPError:
        return None
    return None


def _delete_quietly(client, path):
    try:
        client.delete(path)
    except ftpclient.FTPError:
        pass


def _clean_remote_parts(client, root):
    """Remove .part files under the app folder on the USB drive left by a closed app.

    Only the app folder <usb>/ps5-aio-studio is read. A real file that ends in
    .part is copied again if it is still in the source folder.
    """
    removed = 0

    def walk(folder, depth):
        nonlocal removed
        try:
            entries = client.listdir(folder)
        except ftpclient.FTPError:
            return
        for entry in entries:
            name = str(entry.get("name") or "")
            path = entry.get("path") or posixpath.join(folder, name)
            if entry.get("dir"):
                if depth < 6:
                    walk(path, depth + 1)
            elif name.lower().endswith(".part"):
                try:
                    client.delete(path)
                    removed += 1
                except ftpclient.FTPError:
                    pass

    walk(root, 0)
    return removed


def _free_bytes(cfg, mount):
    """Free bytes on one PS5 mount from shsrv `df`, or None when shsrv does not answer."""
    try:
        info = parse_df(shell.run(cfg, "df")).get(mount)
        return int(info["avail"]) if info else None
    except Exception:
        return None


def _pc_free_bytes():
    try:
        return shutil.disk_usage(settings.DATA_DIR).free
    except OSError:
        return None


def _check_usb_space(cfg, mount, need):
    if need <= 0:
        return
    free = _free_bytes(cfg, mount)
    if free is not None and free < need:
        raise UsbCopyError(
            "Not enough free space on %s: %s free, the copy needs %s. Nothing was copied."
            % (mount, _fmt(free), _fmt(need))
        )


def _check_pc_space(need):
    if need <= 0:
        return
    free = _pc_free_bytes()
    if free is not None and free < need:
        raise UsbCopyError(
            "Not enough free space on this PC: %s free, the copy needs %s. Nothing was copied."
            % (_fmt(free), _fmt(need))
        )


def list_drives(cfg):
    _check_host(cfg)
    df = {}
    space_error = ""
    try:
        df = parse_df(shell.run(cfg, "df"))
    except Exception:
        df = {}
        space_error = (
            "Free space is not known: the shell server (shsrv) on the PS5 did not answer. "
            "Turn on shsrv or check the shell port, then press Refresh drives."
        )
    else:
        if not df:
            space_error = (
                "Free space is not known: the shell server (shsrv) on the PS5 gave no free-space data. "
                "Check that shsrv is on, then press Refresh drives."
            )
    drives = []
    with ftpclient.PS5FTP(cfg) as client:
        if df:
            mounts = sorted(m for m in df if MOUNT_RE.match(m))
        else:
            mounts = ["/mnt/usb%d" % i for i in range(8)]
        for mount in mounts:
            try:
                entries = client.listdir(mount)
            except ftpclient.FTPError:
                continue
            if not df and not entries:
                # Without df, an empty /mnt/usbN folder is not a mounted drive.
                continue
            info = df.get(mount) or {}
            known = bool(info)
            drives.append({
                "mount": mount, "name": posixpath.basename(mount),
                "total": int(info.get("total") or 0), "free": int(info.get("avail") or 0),
                "used": int(info.get("used") or 0), "capacity": str(info.get("capacity") or ""),
                "space_known": known,
            })
    return {"drives": drives, "shsrv": bool(df), "space_error": space_error}


# -- job state -----------------------------------------------------------------

_job_lock = threading.Lock()
_job = {
    "state": "idle", "direction": "", "kind": "", "mount": "", "target": "",
    "message": "", "error": "", "currentFile": "", "filesDone": 0, "totalFiles": 0,
    "bytesDone": 0, "totalBytes": 0, "started": 0.0, "finished": 0.0, "cancel": False,
}
_cancel = threading.Event()


def _job_running(state):
    return state in ("starting", "running")


def _set_job(**values):
    with _job_lock:
        _job.update(values)


def _add_bytes(count):
    with _job_lock:
        _job["bytesDone"] += int(count)


def _is_cancelled():
    return _cancel.is_set()


def job_status():
    with _job_lock:
        snap = dict(_job)
    snap["active"] = _job_running(snap["state"])
    if snap["state"] == "running" and snap["started"]:
        elapsed = max(0.2, time.time() - snap["started"])
        speed = snap["bytesDone"] / elapsed
        snap["speed"] = speed
        remaining = max(0, snap["totalBytes"] - snap["bytesDone"])
        snap["eta"] = int(remaining / speed) if speed > 1 else None
    else:
        snap["speed"] = 0.0
        snap["eta"] = None
    return snap


def cancel_job():
    with _job_lock:
        if not _job_running(_job["state"]):
            return False
        _job["cancel"] = True
    _cancel.set()
    return True


# -- copy work -----------------------------------------------------------------

def _remove_local(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _download_file(client, remote, local, size, rel, add, cancelled):
    os.makedirs(os.path.dirname(local), exist_ok=True)
    try:
        client.download(remote, local, progress=add, should_cancel=cancelled)
    except ftpclient.FTPCancelled:
        raise _Cancelled()
    except ftpclient.FTPError as exc:
        raise UsbCopyError("The download of %s failed. %s" % (rel, exc))
    if os.path.getsize(local) != size:
        raise UsbCopyError("The download of %s did not have the expected size. Nothing more was copied." % rel)


def _upload_file(client, local, target, size, rel, where, add, cancelled):
    part = target + ".part"
    try:
        client.upload(local, part, ensure_parent=True, progress=add, should_cancel=cancelled)
    except ftpclient.FTPCancelled:
        _delete_quietly(client, part)
        raise _Cancelled()
    except ftpclient.FTPError as exc:
        _delete_quietly(client, part)
        raise UsbCopyError("The upload of %s to %s failed. %s" % (rel, where, exc))
    got = _remote_size(client, part)
    if got is not None and got != size:
        _delete_quietly(client, part)
        raise UsbCopyError(
            "The copy of %s on %s has the wrong size (%s, expected %s)." % (rel, where, got, size)
        )
    if _remote_size(client, target) is not None:
        try:
            client.delete(target)
        except ftpclient.FTPError as exc:
            _delete_quietly(client, part)
            raise UsbCopyError("Cannot replace %s on %s. %s" % (rel, where, exc))
    try:
        client.rename(part, target)
    except ftpclient.FTPError as exc:
        _delete_quietly(client, part)
        raise UsbCopyError("Cannot save %s on %s. %s" % (rel, where, exc))
    got = _remote_size(client, target)
    if got is not None and got != size:
        raise UsbCopyError(
            "The copy of %s on %s has the wrong size (%s, expected %s)." % (rel, where, got, size)
        )


def _validate(cfg, body):
    _check_host(cfg)
    body = body if isinstance(body, dict) else {}
    mount = _check_mount(body.get("mount"))
    direction = str(body.get("direction") or "").strip().lower()
    kind = str(body.get("kind") or "").strip().lower()
    spec = {"mount": mount, "direction": direction, "kind": kind}
    if direction == "to_usb":
        if kind == "saves":
            user = str(body.get("user") or "").strip()
            platform = str(body.get("platform") or "ps5").strip().lower()
            title_id = str(body.get("titleId") or "").strip()
            if not USER_RE.match(user):
                raise UsbCopyError("The console user is not valid.")
            if platform not in ("ps5", "ps4"):
                raise UsbCopyError("The save platform is not valid.")
            if not TITLE_RE.match(title_id):
                raise UsbCopyError("The save title ID is not valid.")
            spec.update(user=user, platform=platform, titleId=title_id)
        elif kind not in ("pc_payloads", "payloads", "screenshots", "clips", "pkgs"):
            raise UsbCopyError("Pick what to copy to the USB drive.")
    elif direction == "from_usb":
        if kind not in FROM_USB_KINDS:
            raise UsbCopyError("Pick what to copy from the USB drive.")
    else:
        raise UsbCopyError("Pick a copy direction.")
    return spec


def _same_on_usb(client, target, size):
    got = _remote_size(client, target)
    return got is not None and got == size


def _same_on_pc(local, size):
    try:
        return os.path.isfile(local) and os.path.getsize(local) == size
    except OSError:
        return False


def _to_usb_message(copied, skipped, copied_bytes, target_label):
    if not copied:
        if len(skipped) == 1:
            return "The file was already on the USB drive in %s. Nothing was copied." % target_label
        return "All %d files were already on the USB drive in %s. Nothing was copied." % (
            len(skipped), target_label
        )
    message = "Copied %d file%s (%s) to %s on the USB drive." % (
        len(copied), "" if len(copied) == 1 else "s", _fmt(copied_bytes), target_label
    )
    if skipped:
        message += " Skipped %d file%s that were already there." % (
            len(skipped), "" if len(skipped) == 1 else "s"
        )
    return message


def _from_usb_message(copied, skipped, copied_bytes, rel_target):
    if not copied:
        if len(skipped) == 1:
            return "The file was already in %s on this PC. Nothing was copied." % rel_target
        return "All %d files were already in %s on this PC. Nothing was copied." % (
            len(skipped), rel_target
        )
    message = "Copied %d file%s (%s) from the USB drive to %s on this PC." % (
        len(copied), "" if len(copied) == 1 else "s", _fmt(copied_bytes), rel_target
    )
    if skipped:
        message += " Skipped %d file%s that were already there." % (
            len(skipped), "" if len(skipped) == 1 else "s"
        )
    return message


def _run_copy(cfg, spec, update=None, add=None, cancelled=None):
    update = update or (lambda **values: None)
    add = add or (lambda count: None)
    cancelled = cancelled or (lambda: False)
    mount = spec["mount"]
    direction = spec["direction"]
    kind = spec["kind"]
    settings.ensure_dirs()
    temp_dir = os.path.join(settings.TMP_DIR, "usb-" + uuid.uuid4().hex[:10])
    os.makedirs(temp_dir, exist_ok=True)
    try:
        with ftpclient.PS5FTP(cfg) as client:
            try:
                client.listdir(mount)
            except ftpclient.FTPError:
                raise UsbCopyError("The USB drive %s is not mounted on the PS5 now." % mount)
            _check_mounted(cfg, client, mount)
            _clean_remote_parts(client, posixpath.join(mount, USB_ROOT))
            if direction == "to_usb":
                if kind == "pc_payloads":
                    target_root = posixpath.join(mount, USB_ROOT, "payloads")
                    names = sorted(
                        name for name in os.listdir(settings.LIB_DIR)
                        if os.path.isfile(os.path.join(settings.LIB_DIR, name))
                    )
                    if not names:
                        raise UsbCopyError("The payload library on this PC is empty.")
                    todo, skipped = [], []
                    for name in names:
                        _safe_name(name)
                        path = os.path.join(settings.LIB_DIR, name)
                        size = os.path.getsize(path)
                        if _same_on_usb(client, posixpath.join(target_root, name), size):
                            skipped.append({"name": name, "size": size})
                        else:
                            todo.append((path, name, size))
                    need = sum(size for _path, _name, size in todo)
                    _check_usb_space(cfg, mount, need)
                    update(
                        target=target_root, totalFiles=len(todo), totalBytes=need, bytesDone=0,
                        message="Copying %d file%s to %s on the USB drive..." % (
                            len(todo), "" if len(todo) == 1 else "s", target_root
                        ) if todo else "Checking the files already on the USB drive...",
                    )
                    if todo:
                        try:
                            client.makedirs(target_root)
                        except ftpclient.FTPError as exc:
                            raise UsbCopyError(
                                "Cannot create the folder %s on the USB drive. %s" % (target_root, exc)
                            )
                    copied, copied_bytes = [], 0
                    for path, name, size in todo:
                        if cancelled():
                            raise _Cancelled()
                        update(currentFile=name)
                        target = posixpath.join(target_root, name)
                        _upload_file(client, path, target, size, name, "the USB drive", add, cancelled)
                        copied.append({"name": name, "size": size})
                        copied_bytes += size
                        update(filesDone=len(copied))
                    target_label = target_root
                else:
                    if kind == "saves":
                        sub = "savedata_prospero" if spec["platform"] == "ps5" else "savedata"
                        source = posixpath.join("/user/home", spec["user"], sub, spec["titleId"])
                        folder = posixpath.join("saves", spec["user"], spec["platform"], spec["titleId"])
                    else:
                        source, folder = KINDS[kind]
                    target_root = posixpath.join(mount, USB_ROOT, folder)
                    try:
                        files = _files_under(client, source)
                    except ftpclient.FTPError:
                        raise UsbCopyError("No files were found in %s." % source)
                    if not files:
                        raise UsbCopyError("No files were found in %s." % source)
                    todo, skipped = [], []
                    for remote_path, rel, size in files:
                        if _same_on_usb(client, posixpath.join(target_root, rel), size):
                            skipped.append({"name": rel, "size": size})
                        else:
                            todo.append((remote_path, rel, size))
                    need = sum(size for _remote, _rel, size in todo)
                    _check_usb_space(cfg, mount, need)
                    # Files pass through this PC one at a time, so the temp folder needs the biggest file.
                    _check_pc_space(max((size for _remote, _rel, size in todo), default=0))
                    # Each file moves twice: PS5 -> this PC, then this PC -> USB drive.
                    update(
                        target=target_root, totalFiles=len(todo), totalBytes=need * 2, bytesDone=0,
                        message="Copying %d file%s to %s on the USB drive..." % (
                            len(todo), "" if len(todo) == 1 else "s", target_root
                        ) if todo else "Checking the files already on the USB drive...",
                    )
                    if todo:
                        try:
                            client.makedirs(target_root)
                        except ftpclient.FTPError as exc:
                            raise UsbCopyError(
                                "Cannot create the folder %s on the USB drive. %s" % (target_root, exc)
                            )
                    copied, copied_bytes = [], 0
                    for remote_path, rel, size in todo:
                        if cancelled():
                            raise _Cancelled()
                        update(currentFile=rel)
                        local = os.path.join(temp_dir, rel.replace("/", os.sep))
                        _download_file(client, remote_path, local, size, rel, add, cancelled)
                        _upload_file(
                            client, local, posixpath.join(target_root, rel), size, rel,
                            "the USB drive", add, cancelled,
                        )
                        _remove_local(local)
                        copied.append({"name": rel, "size": size})
                        copied_bytes += size
                        update(filesDone=len(copied))
                    target_label = target_root
                message = _to_usb_message(copied, skipped, copied_bytes, target_label)
                return {
                    "ok": True, "direction": direction, "kind": kind, "mount": mount,
                    "target": target_label, "copied": copied, "skipped": skipped,
                    "files": len(copied), "bytes": copied_bytes, "message": message,
                }
            if direction == "from_usb":
                folder = FROM_USB_KINDS[kind]
                source_root = posixpath.join(mount, USB_ROOT, folder)
                drive_name = posixpath.basename(mount)
                target_root = os.path.join(settings.DATA_DIR, "usb", drive_name, folder)
                try:
                    files = _files_under(client, source_root)
                except ftpclient.FTPError:
                    raise UsbCopyError("No files were found on the USB drive in %s." % source_root)
                if not files:
                    raise UsbCopyError("No files were found on the USB drive in %s." % source_root)
                todo, skipped = [], []
                for remote_path, rel, size in files:
                    local = os.path.join(target_root, rel.replace("/", os.sep))
                    if _same_on_pc(local, size):
                        skipped.append({"name": rel, "size": size})
                    else:
                        todo.append((remote_path, rel, size))
                need = sum(size for _remote, _rel, size in todo)
                _check_pc_space(need)
                rel_target = "data/usb/%s/%s" % (drive_name, folder)
                update(
                    target=rel_target, totalFiles=len(todo), totalBytes=need, bytesDone=0,
                    message="Copying %d file%s from the USB drive to this PC..." % (
                        len(todo), "" if len(todo) == 1 else "s"
                    ) if todo else "Checking the files already on this PC...",
                )
                copied, copied_bytes = [], 0
                for remote_path, rel, size in todo:
                    if cancelled():
                        raise _Cancelled()
                    update(currentFile=rel)
                    local = os.path.join(target_root, rel.replace("/", os.sep))
                    os.makedirs(os.path.dirname(local), exist_ok=True)
                    part = os.path.join(
                        os.path.dirname(local), ".ps5aio-" + uuid.uuid4().hex[:12] + ".part"
                    )
                    try:
                        client.download(remote_path, part, progress=add, should_cancel=cancelled)
                    except ftpclient.FTPCancelled:
                        _remove_local(part)
                        raise _Cancelled()
                    except ftpclient.FTPError as exc:
                        _remove_local(part)
                        raise UsbCopyError("The copy of %s from the USB drive failed. %s" % (rel, exc))
                    if not os.path.isfile(part) or os.path.getsize(part) != size:
                        _remove_local(part)
                        raise UsbCopyError("The copy of %s from the USB drive has the wrong size." % rel)
                    os.replace(part, local)
                    copied.append({"name": rel, "size": size})
                    copied_bytes += size
                    update(filesDone=len(copied))
                message = _from_usb_message(copied, skipped, copied_bytes, rel_target)
                return {
                    "ok": True, "direction": direction, "kind": kind, "mount": mount,
                    "target": rel_target, "copied": copied, "skipped": skipped,
                    "files": len(copied), "bytes": copied_bytes, "message": message,
                }
            raise UsbCopyError("Pick a copy direction.")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _job_worker(cfg, spec):
    try:
        if _is_cancelled():
            raise _Cancelled()
        _set_job(state="running", message="Reading the files to copy...")
        result = _run_copy(cfg, spec, update=_set_job, add=_add_bytes, cancelled=_is_cancelled)
        _set_job(
            state="done", message=result["message"], target=result["target"],
            currentFile="", filesDone=result["files"], totalFiles=result["files"],
            bytesDone=result["bytes"], totalBytes=result["bytes"], finished=time.time(),
        )
    except _Cancelled:
        _set_job(
            state="cancelled", currentFile="",
            message="Copy cancelled. Files already copied stay on the target. Press Copy again to continue.",
            finished=time.time(),
        )
    except Exception as exc:
        _set_job(
            state="error", error=str(exc), message="The copy stopped: %s" % exc,
            currentFile="", finished=time.time(),
        )


def start_copy(cfg, body):
    """Check the request and run the USB copy as a background job."""
    spec = _validate(cfg, body)
    with _job_lock:
        if _job_running(_job["state"]):
            raise UsbCopyError("A USB copy job is already running. Wait for it to finish or press Stop first.")
        _cancel.clear()
        _job.update({
            "state": "starting", "direction": spec["direction"], "kind": spec["kind"],
            "mount": spec["mount"], "target": "", "message": "Starting the copy...", "error": "",
            "currentFile": "", "filesDone": 0, "totalFiles": 0, "bytesDone": 0, "totalBytes": 0,
            "started": time.time(), "finished": 0.0, "cancel": False,
        })
    threading.Thread(target=_job_worker, args=(dict(cfg or {}), spec), daemon=True, name="usbcopy").start()
    return job_status()


def copy(cfg, body):
    """Run one USB copy now and return the result. body: {mount, direction, kind, user?, platform?, titleId?}."""
    return _run_copy(cfg, _validate(cfg, body))
