"""FTP client for the PS5 FTP server (nexHEN default: port 2121)."""

import ftplib
import hashlib
import io
import os
import posixpath


class FTPError(Exception):
    pass


class FTPCancelled(FTPError):
    """The transfer was stopped because the user cancelled the copy."""


# Tree transfers (uploads, archive unpack, folder copy, zip download) must not stop a
# big game dump: a full PS5 library dump can hold hundreds of thousands of files.
MAX_TREE_FILES = 2000000
MAX_TREE_DEPTH = 32


def norm(path):
    text = str(path or "/").strip().replace("\\", "/")
    if not text.startswith("/"):
        text = "/" + text
    return posixpath.normpath(text)


def _fmt_modify(value):
    digits = "".join(ch for ch in str(value) if ch.isdigit())
    if len(digits) >= 12:
        return "%s-%s-%s %s:%s" % (
            digits[0:4], digits[4:6], digits[6:8], digits[8:10], digits[10:12]
        )
    return ""


def _wrap(exc):
    text = str(exc) or exc.__class__.__name__
    return FTPError("PS5 FTP error: %s" % text)


def _disable_self_mode(ftp):
    """Turn off ftpsrv's SELF transfer mode on this connection.

    Newer ftpsrv servers can unpack fake-signed SELF files (4f 15 3d 1d) on the fly:
    SIZE, LIST and RETR then show the ELF inside, not the file on the console. That
    breaks upload checks and returns a different file on download. The SELF command
    toggles the mode for this connection; older servers answer 500/502 and are fine.
    """
    for _ in range(2):
        try:
            reply = str(ftp.sendcmd("SELF"))
        except (ftplib.error_perm, ftplib.error_reply):
            return
        except ftplib.all_errors:
            return
        low = reply.lower()
        if "disabled" in low:
            return
        if "enabled" not in low:
            return


class PS5FTP:
    def __init__(self, cfg, timeout=10):
        self.host = str(cfg.get("host") or "").strip()
        self.port = int(cfg.get("ftp_port") or 2121)
        self.user = cfg.get("ftp_user") or "anonymous"
        self.password = cfg.get("ftp_pass") or ""
        self.timeout = timeout
        self.ftp = None

    def __enter__(self):
        if not self.host:
            raise FTPError("No PS5 address is set. Open Settings and enter the IP address of your PS5.")
        try:
            ftp = ftplib.FTP(timeout=self.timeout)
            ftp.connect(self.host, self.port)
            ftp.login(self.user, self.password)
            ftp.set_pasv(True)
        except ftplib.all_errors as exc:
            raise FTPError(
                "Cannot use the FTP server at %s:%s. Check that the PS5 is on and that the FTP server "
                "is on in nexHEN (port 2121). [%s]" % (self.host, self.port, exc)
            ) from exc
        self.ftp = ftp
        _disable_self_mode(ftp)
        return self

    def __exit__(self, exc_type, exc, tb):
        if self.ftp is not None:
            try:
                self.ftp.quit()
            except Exception:
                try:
                    self.ftp.close()
                except Exception:
                    pass
        return False

    # -- reading -----------------------------------------------------------

    def listdir(self, path):
        target = norm(path)
        try:
            try:
                listing = list(self.ftp.mlsd(target, facts=["type", "size", "modify"]))
            except ftplib.error_perm as exc:
                code = str(exc)[:3]
                if code not in ("500", "501", "502"):
                    raise
                entries = self._list_plain(target)
            else:
                entries = []
                for name, facts in listing:
                    if name in (".", ".."):
                        continue
                    is_dir = facts.get("type") == "dir"
                    try:
                        size = 0 if is_dir else int(facts.get("size") or 0)
                    except ValueError:
                        size = 0
                    entries.append({
                        "name": name,
                        "path": posixpath.join(target, name),
                        "dir": is_dir,
                        "size": size,
                        "modified": _fmt_modify(facts.get("modify", "")),
                    })
            entries.sort(key=lambda item: (not item["dir"], item["name"].lower()))
            return entries
        except ftplib.all_errors as exc:
            raise _wrap(exc) from exc

    def _list_plain(self, target):
        lines = []
        self.ftp.retrlines("LIST " + target, lines.append)
        entries = []
        for line in lines:
            parts = line.split(None, 8)
            if len(parts) < 9:
                continue
            name = parts[8]
            if name in (".", ".."):
                continue
            is_dir = parts[0].startswith("d")
            try:
                size = 0 if is_dir else int(parts[4])
            except ValueError:
                size = 0
            entries.append({
                "name": name,
                "path": posixpath.join(target, name),
                "dir": is_dir,
                "size": size,
                "modified": " ".join(parts[5:8]),
            })
        return entries

    def download(self, remote_path, local_path, progress=None, should_cancel=None):
        """Copy a remote file to this PC. Optional callbacks report bytes and stop the copy."""
        target = norm(remote_path)

        def on_chunk(chunk):
            if should_cancel and should_cancel():
                raise FTPCancelled("The copy was cancelled.")
            local.write(chunk)
            if progress:
                progress(len(chunk))

        try:
            with open(local_path, "wb") as local:
                self.ftp.retrbinary("RETR " + target, on_chunk, blocksize=256 * 1024)
        except FTPCancelled:
            try:
                os.remove(local_path)
            except OSError:
                pass
            raise
        except ftplib.all_errors as exc:
            try:
                os.remove(local_path)
            except OSError:
                pass
            raise _wrap(exc) from exc

    def download_bytes(self, remote_path, limit=512 * 1024):
        """Return up to `limit` bytes of a remote file."""
        target = norm(remote_path)
        buf = io.BytesIO()
        try:
            self.ftp.retrbinary("RETR " + target, buf.write, blocksize=64 * 1024)
        except ftplib.all_errors as exc:
            raise _wrap(exc) from exc
        return buf.getvalue()[:limit]

    def stream_sha256(self, remote_path, progress=None, should_cancel=None):
        """Read a remote file over FTP into SHA-256 without saving it to disk."""
        target = norm(remote_path)
        digest = hashlib.sha256()

        def on_chunk(chunk):
            if should_cancel and should_cancel():
                raise FTPError("The compare was cancelled.")
            digest.update(chunk)
            if progress:
                progress(len(chunk))

        try:
            self.ftp.retrbinary("RETR " + target, on_chunk, blocksize=256 * 1024)
        except ftplib.all_errors as exc:
            raise _wrap(exc) from exc
        return digest.hexdigest()

    def download_tree(self, remote_dir, local_dir, max_files=MAX_TREE_FILES, max_depth=MAX_TREE_DEPTH):
        """Copy a remote folder (and its subfolders) to a local folder. Returns the file count."""
        count = [0]

        def safe_part(name):
            text = str(name or "")
            if not text or text in (".", "..") or "/" in text or "\\" in text or "\x00" in text:
                raise FTPError("The PS5 folder has a file name that cannot be saved on this PC: %r" % text[:80])
            return text

        def walk(rdir, ldir, depth):
            if depth > max_depth:
                raise FTPError("The folder is nested more than %d levels deep." % max_depth)
            os.makedirs(ldir, exist_ok=True)
            for entry in self.listdir(rdir):
                part = safe_part(entry["name"])
                target = os.path.join(ldir, part)
                if entry["dir"]:
                    walk(entry["path"], target, depth + 1)
                else:
                    count[0] += 1
                    if count[0] > max_files:
                        raise FTPError("The folder has more than %d files. Zip a smaller folder." % max_files)
                    self.download(entry["path"], target)

        walk(norm(remote_dir), local_dir, 0)
        return count[0]

    # -- writing -----------------------------------------------------------

    def mkdir(self, path):
        try:
            self.ftp.mkd(norm(path))
        except ftplib.all_errors as exc:
            raise _wrap(exc) from exc

    def makedirs(self, path):
        """Create a folder and its parents. Existing folders are ignored."""
        target = norm(path)
        if target == "/":
            return
        current = ""
        for part in [p for p in target.split("/") if p]:
            current += "/" + part
            try:
                self.ftp.mkd(current)
            except ftplib.error_perm:
                pass
            except ftplib.all_errors as exc:
                raise _wrap(exc) from exc

    def rename(self, src, dst):
        try:
            self.ftp.rename(norm(src), norm(dst))
        except ftplib.all_errors as exc:
            raise _wrap(exc) from exc

    def chmod(self, path, mode):
        """Set file or folder permissions with SITE CHMOD. Not every FTP server allows it."""
        try:
            self.ftp.sendcmd("SITE CHMOD %o %s" % (int(mode), norm(path)))
        except ftplib.all_errors as exc:
            raise _wrap(exc) from exc

    def delete(self, path, is_dir=False):
        target = norm(path)
        if target == "/":
            raise FTPError("You cannot delete the root folder.")
        try:
            if is_dir:
                self.ftp.rmd(target)
            else:
                self.ftp.delete(target)
        except ftplib.all_errors as exc:
            raise _wrap(exc) from exc

    def upload(self, local_path, remote_path, ensure_parent=False, progress=None, should_cancel=None):
        """Copy a local file to the console. Optional callbacks report bytes and stop the copy."""
        target = norm(remote_path)
        if ensure_parent:
            self.makedirs(posixpath.dirname(target))

        class Reader:
            def __init__(self, handle):
                self.handle = handle

            def read(self, size=-1):
                if should_cancel and should_cancel():
                    raise FTPCancelled("The copy was cancelled.")
                try:
                    chunk = self.handle.read(size)
                except OSError as exc:
                    raise FTPError(
                        "Cannot read the local file %s on this PC: %s"
                        % (os.path.basename(local_path), exc)
                    ) from exc
                if chunk and progress:
                    progress(len(chunk))
                return chunk

        try:
            local = open(local_path, "rb")
        except OSError as exc:
            raise FTPError(
                "Cannot read the local file %s on this PC: %s"
                % (os.path.basename(local_path), exc)
            ) from exc
        try:
            with local:
                self.ftp.storbinary("STOR " + target, Reader(local), blocksize=256 * 1024)
        except FTPCancelled:
            raise
        except FTPError:
            raise
        except ftplib.all_errors as exc:
            raise _wrap(exc) from exc

    def remote_size(self, remote_path):
        """Return the size of a remote file, or None when it is not there."""
        target = norm(remote_path)
        parent = posixpath.dirname(target) or "/"
        name = posixpath.basename(target)
        try:
            entries = self.listdir(parent)
        except FTPError:
            return None
        for entry in entries:
            if not entry["dir"] and entry["name"] == name:
                return int(entry.get("size") or 0)
        return None

    def upload_resume(self, local_path, remote_path, ensure_parent=False):
        """Upload a file and skip the transfer when the same size is on the PS5.

        Returns 'skipped' when the remote file already has the same size, or
        'uploaded'. A smaller or larger remote file is replaced by a full STOR,
        because appending could mix bytes from a different file. Resuming a
        stopped upload is done on this PC: the browser sends the rest of the
        saved .part file and this method sends the full file at the end.
        """
        target = norm(remote_path)
        if ensure_parent:
            self.makedirs(posixpath.dirname(target))
        size = os.path.getsize(local_path)
        remote = self.remote_size(target)
        if remote is not None and size > 0 and remote == size:
            return "skipped"
        try:
            with open(local_path, "rb") as local:
                self.ftp.storbinary("STOR " + target, local, blocksize=64 * 1024)
        except ftplib.all_errors as exc:
            raise _wrap(exc) from exc
        return "uploaded"

    def upload_tree(self, local_dir, remote_dir, max_files=MAX_TREE_FILES):
        """Copy a local folder (and its subfolders) to a remote folder. Returns the file count."""
        base = norm(remote_dir)
        self.makedirs(base)
        count = 0
        for current, dirs, files in os.walk(local_dir):
            dirs.sort()
            files.sort()
            rel = os.path.relpath(current, local_dir)
            remote = base if rel in (".", "") else posixpath.join(base, rel.replace("\\", "/"))
            self.makedirs(remote)
            for filename in files:
                count += 1
                if count > max_files:
                    raise FTPError("The folder has more than %d files. It was not uploaded." % max_files)
                self.upload(os.path.join(current, filename), posixpath.join(remote, filename))
        return count

    def read_text(self, remote_path, missing_ok=False, limit=512 * 1024):
        """Return the file as UTF-8 text. With missing_ok, a missing file (550) returns None."""
        target = norm(remote_path)
        buf = io.BytesIO()
        try:
            self.ftp.retrbinary("RETR " + target, buf.write, blocksize=64 * 1024)
        except ftplib.error_perm as exc:
            if missing_ok and str(exc).startswith("550"):
                return None
            raise _wrap(exc) from exc
        except ftplib.all_errors as exc:
            raise _wrap(exc) from exc
        return buf.getvalue()[:limit].decode("utf-8", "replace")

    def write_text(self, remote_path, text, ensure_parent=False):
        target = norm(remote_path)
        if ensure_parent:
            self.makedirs(posixpath.dirname(target))
        buf = io.BytesIO(str(text).encode("utf-8"))
        try:
            self.ftp.storbinary("STOR " + target, buf, blocksize=64 * 1024)
        except ftplib.all_errors as exc:
            raise _wrap(exc) from exc

    def write_bytes(self, remote_path, data, atomic=True):
        """Write bytes to a remote file.

        With atomic (the default), the data goes to a temp file in the same folder
        and is renamed over the old file, so the old file stays intact on an error.
        """
        target = norm(remote_path)
        temp = target + ".ps_refresh_tmp"
        try:
            self.ftp.storbinary("STOR " + (temp if atomic else target), io.BytesIO(data), blocksize=64 * 1024)
            if not atomic:
                return
            try:
                self.ftp.rename(temp, target)
            except ftplib.all_errors:
                try:
                    self.ftp.delete(temp)
                except ftplib.all_errors:
                    pass
                raise
        except ftplib.all_errors as exc:
            raise _wrap(exc) from exc
