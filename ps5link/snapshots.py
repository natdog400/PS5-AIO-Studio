"""Save and restore nexHEN config files on this PC. Read and write over FTP only.

A snapshot keeps /data/nexHEN/config.ini, payloads.ini and plugins.ini with
their SHA-256 in data/backups/nexhen/<stamp>/snapshot.json. Restore writes the
saved files back and keeps a safety snapshot of the console files first.
"""

import hashlib
import json
import os
import re
import shutil
import time

from . import ftpclient, settings

FILES = ("config.ini", "payloads.ini", "plugins.ini")
REMOTE_DIR = "/data/nexHEN"
SNAPSHOT_RE = re.compile(r"^[0-9]{8}-[0-9]{6}(-[0-9]{1,3})?$")


class SnapshotError(Exception):
    pass


def _root():
    return os.path.join(settings.BACKUP_DIR, "nexhen")


def _check_id(snapshot_id):
    snapshot_id = str(snapshot_id or "").strip()
    if not SNAPSHOT_RE.match(snapshot_id):
        raise SnapshotError("That snapshot name is not valid.")
    return snapshot_id


def _check_host(cfg):
    if not str(cfg.get("host") or "").strip():
        raise SnapshotError("No PS5 address is set. Open Settings and enter the IP address of your console.")


def _next_folder():
    base = time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(_root(), base)
    bump = 1
    while os.path.isdir(path):
        path = os.path.join(_root(), "%s-%d" % (base, bump))
        bump += 1
    return path


def _read_console(cfg):
    """Return {file name: text or None} for the nexHEN files on the PS5."""
    files = {}
    with ftpclient.PS5FTP(cfg) as client:
        for name in FILES:
            files[name] = client.read_text(REMOTE_DIR + "/" + name, missing_ok=True)
    return files


def save_snapshot(cfg, note=""):
    """Read the nexHEN files from the PS5 and keep them in data/backups/nexhen."""
    _check_host(cfg)
    files = _read_console(cfg)
    if not any(text is not None for text in files.values()):
        raise SnapshotError(
            "No nexHEN config files were found on the PS5 (config.ini, payloads.ini, plugins.ini)."
        )
    folder = _next_folder()
    os.makedirs(folder, exist_ok=True)
    manifest = {
        "id": os.path.basename(folder),
        "time": time.strftime("%Y-%m-%d %H:%M"),
        "note": str(note or "")[:200],
        "files": {},
        "missing": [name for name, text in files.items() if text is None],
    }
    for name, text in files.items():
        if text is None:
            continue
        raw = text.encode("utf-8")
        with open(os.path.join(folder, name), "wb") as f:
            f.write(raw)
        manifest["files"][name] = {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    with open(os.path.join(folder, "snapshot.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    return manifest


def list_snapshots():
    """Newest first."""
    root = _root()
    out = []
    if not os.path.isdir(root):
        return out
    for snapshot_id in sorted(os.listdir(root), reverse=True):
        folder = os.path.join(root, snapshot_id)
        if not os.path.isdir(folder):
            continue
        try:
            with open(os.path.join(folder, "snapshot.json"), "r", encoding="utf-8") as f:
                manifest = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(manifest, dict):
            continue
        out.append({
            "id": snapshot_id,
            "time": str(manifest.get("time") or ""),
            "note": str(manifest.get("note") or ""),
            "files": manifest.get("files") or {},
            "missing": manifest.get("missing") or [],
        })
    return out


def read_snapshot(snapshot_id):
    snapshot_id = _check_id(snapshot_id)
    folder = os.path.join(_root(), snapshot_id)
    try:
        with open(os.path.join(folder, "snapshot.json"), "r", encoding="utf-8") as f:
            manifest = json.load(f)
    except (OSError, ValueError):
        raise SnapshotError("That snapshot is not on this PC.")
    data = {}
    for name in FILES:
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        with open(path, "rb") as f:
            raw = f.read()
        wanted = ((manifest.get("files") or {}).get(name) or {}).get("sha256")
        if wanted and hashlib.sha256(raw).hexdigest() != wanted:
            raise SnapshotError("Snapshot file %s is damaged on this PC. It was not sent." % name)
        try:
            data[name] = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise SnapshotError("Snapshot file %s is not text. It was not sent." % name)
    if not data:
        raise SnapshotError("That snapshot has no config files.")
    return manifest, data


def restore_snapshot(cfg, snapshot_id):
    """Save the current console files first, then write the snapshot files back."""
    _check_host(cfg)
    manifest, data = read_snapshot(snapshot_id)
    before = save_snapshot(cfg, note="before restore of " + str(snapshot_id))
    with ftpclient.PS5FTP(cfg) as client:
        for name in FILES:
            if name not in data:
                continue
            client.write_text(REMOTE_DIR + "/" + name, data[name], ensure_parent=True)
    return {
        "snapshot": str(snapshot_id),
        "restored": [name for name in FILES if name in data],
        "before": before["id"],
        "time": manifest.get("time") or "",
    }


def delete_snapshot(snapshot_id):
    snapshot_id = _check_id(snapshot_id)
    folder = os.path.join(_root(), snapshot_id)
    if not os.path.isdir(folder):
        raise SnapshotError("That snapshot is not on this PC.")
    shutil.rmtree(folder, ignore_errors=False)
    return {"deleted": snapshot_id}
