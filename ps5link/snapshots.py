"""Save and restore HEN config files on this PC. Read and write over FTP only.

A snapshot keeps the config files of one HEN with their SHA-256 and remote
paths in data/backups/<hen>/<stamp>/snapshot.json:

  nexHEN    /data/nexHEN/config.ini, payloads.ini, plugins.ini
  etaHEN    /data/etaHEN/config.ini
  OnionHEN  /data/OnionHEN/config.ini (also /data/onionHEN/config.ini and
            /user/data/OnionHEN/config.ini)

Restore writes the saved files back to the paths they came from, and keeps a
safety snapshot of the console files of that moment first.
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

HENS = {
    "nexhen": {
        "id": "nexhen",
        "label": "nexHEN",
        "files": ("config.ini", "payloads.ini", "plugins.ini"),
        "paths": {
            "config.ini": ("/data/nexHEN/config.ini",),
            "payloads.ini": ("/data/nexHEN/payloads.ini",),
            "plugins.ini": ("/data/nexHEN/plugins.ini",),
        },
        "backup": "nexhen",
    },
    "etahen": {
        "id": "etahen",
        "label": "etaHEN",
        "files": ("config.ini",),
        "paths": {
            "config.ini": ("/data/etaHEN/config.ini",),
        },
        "backup": "etahen",
    },
    "onionhen": {
        "id": "onionhen",
        "label": "OnionHEN",
        "files": ("config.ini",),
        "paths": {
            "config.ini": (
                "/data/OnionHEN/config.ini",
                "/data/onionHEN/config.ini",
                "/user/data/OnionHEN/config.ini",
            ),
        },
        "backup": "onionhen",
    },
}
HEN_IDS = tuple(HENS)


class SnapshotError(Exception):
    pass


def _hen(hen_id):
    key = str(hen_id or "nexhen").strip().lower()
    if key not in HENS:
        raise SnapshotError(
            "Unknown HEN: %s. Use nexhen, etahen or onionhen." % str(hen_id)[:30]
        )
    return HENS[key]


def _root(hen):
    return os.path.join(settings.BACKUP_DIR, hen["backup"])


def _check_id(snapshot_id):
    snapshot_id = str(snapshot_id or "").strip()
    if not SNAPSHOT_RE.match(snapshot_id):
        raise SnapshotError("That snapshot name is not valid.")
    return snapshot_id


def _check_host(cfg):
    if not str(cfg.get("host") or "").strip():
        raise SnapshotError("No PS5 address is set. Open Settings and enter the IP address of your console.")


def _next_folder(hen):
    base = time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(_root(hen), base)
    bump = 1
    while os.path.isdir(path):
        path = os.path.join(_root(hen), "%s-%d" % (base, bump))
        bump += 1
    return path


def _read_console(cfg, hen):
    """Return {file name: (path, text or None)} for the HEN files on the PS5."""
    files = {}
    with ftpclient.PS5FTP(cfg) as client:
        for name in hen["files"]:
            found_path = hen["paths"][name][0]
            text = None
            for path in hen["paths"][name]:
                try:
                    text = client.read_text(path, missing_ok=True)
                except ftpclient.FTPError:
                    text = None
                if text is not None:
                    found_path = path
                    break
            files[name] = (found_path, text)
    return files


def _expected_text(hen):
    paths = []
    for name in hen["files"]:
        for path in hen["paths"][name]:
            if path not in paths:
                paths.append(path)
    return ", ".join(paths)


def _manifest_item(snapshot_id, manifest, hen):
    return {
        "id": snapshot_id,
        "hen": hen["id"],
        "label": hen["label"],
        "time": str(manifest.get("time") or ""),
        "note": str(manifest.get("note") or ""),
        "files": manifest.get("files") or {},
        "missing": manifest.get("missing") or [],
        "paths": manifest.get("paths") or {},
    }


def save_snapshot(cfg, note="", hen="nexhen"):
    """Read one HEN's files from the PS5 and keep them in data/backups/<hen>."""
    info = _hen(hen)
    _check_host(cfg)
    files = _read_console(cfg, info)
    if not any(text is not None for _path, text in files.values()):
        raise SnapshotError(
            "No %s config files were found on the PS5 (%s)." % (info["label"], _expected_text(info))
        )
    folder = _next_folder(info)
    os.makedirs(folder, exist_ok=True)
    manifest = {
        "id": os.path.basename(folder),
        "hen": info["id"],
        "label": info["label"],
        "time": time.strftime("%Y-%m-%d %H:%M"),
        "note": str(note or "")[:200],
        "files": {},
        "missing": [name for name, (_path, text) in files.items() if text is None],
        "paths": {},
    }
    for name, (path, text) in files.items():
        manifest["paths"][name] = path
        if text is None:
            continue
        raw = text.encode("utf-8")
        with open(os.path.join(folder, name), "wb") as f:
            f.write(raw)
        manifest["files"][name] = {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    with open(os.path.join(folder, "snapshot.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    return manifest


def list_snapshots(hen="nexhen"):
    """Newest first, for one HEN folder."""
    info = _hen(hen)
    root = _root(info)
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
        out.append(_manifest_item(snapshot_id, manifest, info))
    return out


def read_snapshot(snapshot_id, hen="nexhen"):
    info = _hen(hen)
    snapshot_id = _check_id(snapshot_id)
    folder = os.path.join(_root(info), snapshot_id)
    try:
        with open(os.path.join(folder, "snapshot.json"), "r", encoding="utf-8") as f:
            manifest = json.load(f)
    except (OSError, ValueError):
        raise SnapshotError("That snapshot is not on this PC.")
    if not isinstance(manifest, dict):
        raise SnapshotError("That snapshot is not on this PC.")
    data = {}
    for name in info["files"]:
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


def _target_path(info, manifest, name):
    saved = str((manifest.get("paths") or {}).get(name) or "")
    allowed = info["paths"].get(name) or ()
    if saved and saved in allowed:
        return saved
    return allowed[0]


def restore_snapshot(cfg, snapshot_id, hen="nexhen"):
    """Save the current console files first, then write the snapshot files back."""
    info = _hen(hen)
    _check_host(cfg)
    manifest, data = read_snapshot(snapshot_id, info["id"])
    before_id = ""
    try:
        before = save_snapshot(cfg, note="before restore of " + str(snapshot_id), hen=info["id"])
        before_id = before["id"]
    except SnapshotError as exc:
        # The console has no config file for this HEN now, so there is nothing to keep first.
        if "were found on the PS5" not in str(exc):
            raise
    restored = []
    with ftpclient.PS5FTP(cfg) as client:
        for name in info["files"]:
            if name not in data:
                continue
            client.write_text(_target_path(info, manifest, name), data[name], ensure_parent=True)
            restored.append(name)
    return {
        "snapshot": str(snapshot_id),
        "hen": info["id"],
        "label": info["label"],
        "restored": restored,
        "before": before_id,
        "time": manifest.get("time") or "",
    }


def delete_snapshot(snapshot_id, hen="nexhen"):
    info = _hen(hen)
    snapshot_id = _check_id(snapshot_id)
    folder = os.path.join(_root(info), snapshot_id)
    if not os.path.isdir(folder):
        raise SnapshotError("That snapshot is not on this PC.")
    shutil.rmtree(folder, ignore_errors=False)
    return {"deleted": snapshot_id, "hen": info["id"]}
