"""Put a PS5 save back into the console's save list (savedata.db) after Restore to PS5.

The console keeps its list of saves in /system_data/savedata_prospero/<user>/db/user/savedata.db.
Deleting a save on the PS5 removes its folder and its row in this database. Copying the
sdimg files back over FTP is not enough: the PS5 Saved Data screen and the game read the
database, so the save does not show again until its row is back (the same steps as
earthonion/garlic-savemgr and phantomptr/ps5upload do on the console).

What this module does:
  1. Copies the console's savedata.db to data/backups/savedata/<user>/<platform>/ first.
  2. Reads the save names and the real save size from the sdimg files (sdimg_<name>):
     the file size in the console save folder, else the PC backup file, and the block
     count written in the sdimg header (offset 0x38, 64 KiB blocks).
  3. Adds the missing row for each save of the title, or fixes a broken row. The free
     block count and system block count are not stored in the save files, so a new row
     gets 0 for both and an existing row keeps the values it has.
  4. Checks the database (integrity check), then writes it over savedata.db in place (same
     file, 644), not as a new file swapped in by rename. The console's save service keeps
     savedata.db open; when the file was replaced by rename the service still used the old
     file and a game mount failed with 0x809F8071 (save folder exists, no database row).
     The console's `savedata.db-corrupt` flag file is removed when the write is good.

Only PS5 saves are changed here. The account and user ID in the new row come from the
other rows of the same user's database, because the console does not keep the account ID
in the save files themselves.
"""

import os
import posixpath
import shutil
import sqlite3
import struct
import tempfile
import time

from . import ftpclient, settings, store

DB_ROOT = "/system_data"
SAVEDATA_SUBDIRS = {"ps5": "savedata_prospero", "ps4": "savedata"}
DB_MODE = 0o644
SDIMG_BLOCK_BYTES = 65536
SDIMG_BLOCK_COUNT_OFFSET = 0x38
SDIMG_BLOCK_SIZE_OFFSET = 0x20


class SavedbError(Exception):
    pass


def db_remote_path(user, platform):
    sub = SAVEDATA_SUBDIRS.get(str(platform or "").lower())
    if not sub:
        raise SavedbError("The save platform is not valid.")
    return posixpath.join(DB_ROOT, sub, str(user), "db", "user", "savedata.db")


def _sdimg_blocks(path):
    """Block count from the sdimg header, or 0 when the header is not valid."""
    try:
        with open(path, "rb") as f:
            head = f.read(SDIMG_BLOCK_COUNT_OFFSET + 4)
    except OSError:
        return 0
    if len(head) < SDIMG_BLOCK_COUNT_OFFSET + 4:
        return 0
    block_size = struct.unpack_from("<I", head, SDIMG_BLOCK_SIZE_OFFSET)[0]
    blocks = struct.unpack_from("<I", head, SDIMG_BLOCK_COUNT_OFFSET)[0]
    if block_size != SDIMG_BLOCK_BYTES or blocks <= 0:
        return 0
    if blocks * block_size != os.path.getsize(path):
        return 0
    return blocks


def save_entries(client, local_folder, remote_folder):
    """Return (dir_name, blocks, size_kib) for the PS5 save images in a PC backup folder.

    The size is the real file size: the console file size when the file is on the console,
    else the PC backup file size. `blocks` comes from the sdimg header when it is valid.
    """
    console_sizes = {}
    try:
        for entry in client.listdir(remote_folder):
            if not entry["dir"]:
                console_sizes[entry["name"]] = int(entry.get("size") or 0)
    except ftpclient.FTPError:
        pass
    out = []
    for name in sorted(os.listdir(local_folder)):
        full = os.path.join(local_folder, name)
        if not os.path.isfile(full) or not name.startswith("sdimg_") or name.endswith(".bin"):
            continue
        dir_name = name[len("sdimg_"):]
        if not dir_name or dir_name.startswith("sce_bu_"):
            continue
        size = console_sizes.get(name) or os.path.getsize(full)
        blocks = _sdimg_blocks(full) or max(1, (int(size) + SDIMG_BLOCK_BYTES - 1) // SDIMG_BLOCK_BYTES)
        size_kib = (int(size) + 1023) // 1024
        out.append((dir_name, blocks, size_kib))
    return out


def _game_title(client, title_id):
    for path in (
        posixpath.join("/user/appmeta", title_id, "param.json"),
        posixpath.join("/user/app", title_id, "sce_sys", "param.json"),
    ):
        try:
            text = client.read_text(path, missing_ok=True, limit=512 * 1024)
        except ftpclient.FTPError:
            text = None
        if text:
            _version, name = store.read_param_version(text)
            if name:
                return name
    return ""


def _load_db(raw):
    work = tempfile.mkdtemp(dir=settings.TMP_DIR, prefix="savedb_")
    path = os.path.join(work, "savedata.db")
    with open(path, "wb") as f:
        f.write(raw)
    try:
        db = sqlite3.connect(path)
    except sqlite3.Error as exc:
        shutil.rmtree(work, ignore_errors=True)
        raise SavedbError("Cannot open the console save database: %s" % exc)
    return db, path, work


def repair(client, user, platform, title_id, local_folder):
    """Add the console save list row(s) for `title_id` from a PC backup folder.

    `client` is an open PS5FTP connection. Returns a dict:
      {"added": [...], "updated": [...], "skipped": str, "backup": str}
    Raises SavedbError when the database cannot be read or written safely.
    """
    platform = str(platform or "").lower()
    if platform != "ps5":
        return {"added": [], "updated": [], "backup": "",
                "skipped": "The save list repair works for PS5 saves only."}
    remote_folder = posixpath.join("/user/home", str(user), "savedata_prospero", title_id)
    entries = save_entries(client, local_folder, remote_folder)
    if not entries:
        return {"added": [], "updated": [], "backup": "",
                "skipped": "No sdimg file was found in the PC backup."}

    db_remote = db_remote_path(user, platform)
    try:
        raw = client.download_bytes(db_remote, limit=16 * 1024 * 1024)
    except ftpclient.FTPError as exc:
        raise SavedbError("Cannot read the PS5 save list (%s): %s" % (db_remote, exc))
    if not raw or not raw.startswith(b"SQLite format 3"):
        raise SavedbError("The PS5 save list is not an SQLite database: %s" % db_remote)

    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup_dir = os.path.join(settings.BACKUP_DIR, "savedata", str(user), platform)
    os.makedirs(backup_dir, exist_ok=True)
    backup = os.path.join(backup_dir, "savedata-%s-before-%s.db" % (stamp, title_id))
    bump = 1
    while os.path.exists(backup):
        bump += 1
        backup = os.path.join(backup_dir, "savedata-%s-before-%s-%d.db" % (stamp, title_id, bump))
    with open(backup, "wb") as f:
        f.write(raw)

    db, path, work = _load_db(raw)
    added, updated = [], []
    try:
        try:
            cols = [row[1] for row in db.execute("PRAGMA table_info(savedata)")]
        except sqlite3.Error as exc:
            raise SavedbError("Cannot read the savedata table: %s" % exc)
        needed = ("title_id", "dir_name", "main_title", "mtime", "blocks", "free_blocks",
                  "size_kib", "account_id", "user_id")
        missing = [c for c in needed if c not in cols]
        if missing:
            raise SavedbError("The savedata table has no %s column." % ", ".join(missing))

        owner = db.execute(
            "SELECT user_id, account_id FROM savedata WHERE user_id != 0 ORDER BY id LIMIT 1"
        ).fetchone()
        if not owner:
            raise SavedbError("The PS5 save list has no rows, so the account ID for user %s cannot be read." % user)
        user_id, account_id = int(owner[0]), int(owner[1])
        if not account_id:
            raise SavedbError("The PS5 save list has no account ID for user %s." % user)
        title_name = _game_title(client, title_id) or title_id
        now = time.strftime("%Y-%m-%dT%H:%M:%S.00Z", time.gmtime())

        for dir_name, blocks, size_kib in entries:
            values = {
                "title_id": title_id,
                "dir_name": dir_name,
                "main_title": title_name,
                "sub_title": "",
                "detail": "",
                "tmp_dir_name": "",
                "is_broken": 0,
                "user_param": 0,
                "blocks": blocks,
                "free_blocks": 0,
                "size_kib": size_kib,
                "mtime": now,
                "fake_broken": 0,
                "account_id": account_id,
                "user_id": user_id,
                "faked_owner": 0,
                "cloud_icon_url": "",
                "cloud_revision": 0,
                "game_title_id": title_id,
                "system_blocks": 0,
                "convert_performance": 0,
                "account_id_in_usb_path": "0000000000000000",
            }
            row = db.execute(
                "SELECT id, is_broken FROM savedata WHERE title_id = ? AND dir_name = ? LIMIT 1",
                (title_id, dir_name),
            ).fetchone()
            if row:
                # free_blocks and system_blocks are not in the save files: keep the row's values.
                fields = ("main_title", "is_broken", "blocks", "size_kib", "mtime",
                          "account_id", "user_id")
                sql = "UPDATE savedata SET %s WHERE id = ?" % ", ".join("%s = ?" % f for f in fields if f in cols)
                db.execute(sql, [values[f] for f in fields if f in cols] + [row[0]])
                updated.append(dir_name)
            else:
                use = [c for c in values if c in cols]
                db.execute(
                    "INSERT INTO savedata (%s) VALUES (%s)" % (", ".join(use), ", ".join("?" for _ in use)),
                    [values[c] for c in use],
                )
                added.append(dir_name)
        db.commit()
        check = db.execute("PRAGMA integrity_check").fetchone()
        if not check or str(check[0]).lower() != "ok":
            raise SavedbError("The changed save list did not pass the integrity check: %s" % (check[0] if check else "no answer"))
    except sqlite3.Error as exc:
        db.close()
        shutil.rmtree(work, ignore_errors=True)
        raise SavedbError("Cannot change the save list database: %s" % exc)
    except SavedbError:
        db.close()
        shutil.rmtree(work, ignore_errors=True)
        raise
    db.close()

    if not added and not updated:
        shutil.rmtree(work, ignore_errors=True)
        return {"added": [], "updated": [], "backup": backup,
                "skipped": "The PS5 save list already has the row for %s." % title_id}

    try:
        # Write over the same file (in place), not a new file moved over it: the console's
        # save service keeps savedata.db open, and a rename leaves it on the old file.
        client.upload(path, db_remote)
    except ftpclient.FTPError as exc:
        rollback = os.path.join(work, "before.db")
        try:
            with open(rollback, "wb") as f:
                f.write(raw)
            client.upload(rollback, db_remote)
        except (OSError, ftpclient.FTPError):
            pass
        shutil.rmtree(work, ignore_errors=True)
        raise SavedbError("Cannot write the PS5 save list: %s" % exc)
    try:
        client.chmod(db_remote, DB_MODE)
    except ftpclient.FTPError:
        pass
    # Stale marker from an earlier failed mount (save folder there, no row in the list).
    try:
        client.delete(db_remote + "-corrupt", is_dir=False)
    except ftpclient.FTPError:
        pass
    shutil.rmtree(work, ignore_errors=True)
    return {"added": added, "updated": updated, "backup": backup, "skipped": ""}


def remove(client, user, platform, title_id):
    """Remove the console save list row(s) for `title_id` after its folder was deleted.

    `client` is an open PS5FTP connection. The database is backed up to
    data/backups/savedata/<user>/<platform>/ first, changed in memory, checked with
    PRAGMA integrity_check, then written over savedata.db in place (same as repair).
    Returns {"removed": [...], "backup": str, "skipped": str}. Raises SavedbError
    when the database cannot be read or written safely; the row(s) are then not changed.
    """
    platform = str(platform or "").lower()
    if platform != "ps5":
        return {"removed": [], "backup": "",
                "skipped": "The save list update works for PS5 saves only."}
    title_id = str(title_id or "").strip()
    db_remote = db_remote_path(user, platform)
    try:
        raw = client.download_bytes(db_remote, limit=16 * 1024 * 1024)
    except ftpclient.FTPError as exc:
        raise SavedbError("Cannot read the PS5 save list (%s): %s" % (db_remote, exc))
    if not raw or not raw.startswith(b"SQLite format 3"):
        raise SavedbError("The PS5 save list is not an SQLite database: %s" % db_remote)

    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup_dir = os.path.join(settings.BACKUP_DIR, "savedata", str(user), platform)
    os.makedirs(backup_dir, exist_ok=True)
    backup = os.path.join(backup_dir, "savedata-%s-before-delete-%s.db" % (stamp, title_id))
    bump = 1
    while os.path.exists(backup):
        bump += 1
        backup = os.path.join(backup_dir, "savedata-%s-before-delete-%s-%d.db" % (stamp, title_id, bump))
    with open(backup, "wb") as f:
        f.write(raw)

    db, path, work = _load_db(raw)
    try:
        try:
            cols = [row[1] for row in db.execute("PRAGMA table_info(savedata)")]
        except sqlite3.Error as exc:
            raise SavedbError("Cannot read the savedata table: %s" % exc)
        if "title_id" not in cols:
            raise SavedbError("The savedata table has no title_id column.")
        rows = db.execute(
            "SELECT dir_name FROM savedata WHERE title_id = ? ORDER BY id", (title_id,)
        ).fetchall()
        removed = [str(r[0]) for r in rows if r and r[0] is not None]
        if not rows:
            shutil.rmtree(work, ignore_errors=True)
            return {"removed": [], "backup": backup,
                    "skipped": "The PS5 save list has no rows for %s." % title_id}
        db.execute("DELETE FROM savedata WHERE title_id = ?", (title_id,))
        db.commit()
        check = db.execute("PRAGMA integrity_check").fetchone()
        if not check or str(check[0]).lower() != "ok":
            raise SavedbError("The changed save list did not pass the integrity check: %s" % (check[0] if check else "no answer"))
    except sqlite3.Error as exc:
        db.close()
        shutil.rmtree(work, ignore_errors=True)
        raise SavedbError("Cannot change the save list database: %s" % exc)
    except SavedbError:
        db.close()
        shutil.rmtree(work, ignore_errors=True)
        raise
    db.close()

    try:
        # In place, like repair: the console's save service keeps savedata.db open.
        client.upload(path, db_remote)
    except ftpclient.FTPError as exc:
        rollback = os.path.join(work, "before.db")
        try:
            with open(rollback, "wb") as f:
                f.write(raw)
            client.upload(rollback, db_remote)
        except (OSError, ftpclient.FTPError):
            pass
        shutil.rmtree(work, ignore_errors=True)
        raise SavedbError("Cannot write the PS5 save list: %s" % exc)
    try:
        client.chmod(db_remote, DB_MODE)
    except ftpclient.FTPError:
        pass
    try:
        client.delete(db_remote + "-corrupt", is_dir=False)
    except ftpclient.FTPError:
        pass
    shutil.rmtree(work, ignore_errors=True)
    return {"removed": removed, "backup": backup, "skipped": ""}
