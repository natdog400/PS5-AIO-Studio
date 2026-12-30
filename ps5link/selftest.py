"""Full live test of the PS5 connection and the toolkit's features.

`run(cfg)` checks each service and feature in turn and returns one row per
check: pass, fail, warn or skip. It never raises for a PS5 problem; the UI
shows the rows as the test report.
"""

import concurrent.futures
import os
import time

from . import autoloader, console, ftpclient, klog, nexhen, pkg, shell, store


def _row(rows, cid, label, status, detail):
    rows.append({"id": cid, "label": label, "status": status, "detail": str(detail)})


def _result(host, rows, started):
    return {
        "ok": True,
        "title": "Full PS5 test",
        "host": host,
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "duration_ms": int((time.monotonic() - started) * 1000),
        "passed": sum(1 for r in rows if r["status"] == "pass"),
        "failed": sum(1 for r in rows if r["status"] == "fail"),
        "warned": sum(1 for r in rows if r["status"] == "warn"),
        "skipped": sum(1 for r in rows if r["status"] == "skip"),
        "results": rows,
    }


def _skip_ftp_rows(rows, detail):
    for cid, label in (
        ("hen-config", "nexHEN config.ini"),
        ("hen-payloads", "nexHEN payloads.ini"),
        ("autoload", "Autoloader autoload.txt"),
    ):
        _row(rows, cid, label, "skip", "Skipped: " + detail)


def _ftp_checks(cfg, rows):
    client = ftpclient.PS5FTP(cfg)
    try:
        client.__enter__()
    except Exception as exc:
        _row(rows, "ftp", "FTP login and /data", "fail", str(exc))
        _skip_ftp_rows(rows, "FTP login failed.")
        return
    try:
        try:
            entries = client.listdir("/data")
            _row(rows, "ftp", "FTP login and /data", "pass",
                 "FTP login works. /data has %d item(s)." % len(entries))
        except Exception as exc:
            _row(rows, "ftp", "FTP login and /data", "fail", str(exc))

        try:
            text = client.read_text(nexhen.CONFIG_INI, missing_ok=True)
            if text is None:
                _row(rows, "hen-config", "nexHEN config.ini", "fail",
                     "config.ini was not found at %s." % nexhen.CONFIG_INI)
            else:
                services = nexhen.parse_services(text)
                on = [key for key, value in services.items() if value]
                off = [key for key, value in services.items() if not value]
                detail = "%d service switch(es) found. On: %s." % (len(services), ", ".join(on) or "none")
                if off:
                    detail += " Off: %s." % ", ".join(off)
                _row(rows, "hen-config", "nexHEN config.ini", "pass", detail)
        except Exception as exc:
            _row(rows, "hen-config", "nexHEN config.ini", "fail", str(exc))

        try:
            ini = client.read_text(nexhen.PAYLOADS_INI, missing_ok=True)
            listed = nexhen.parse_payloads(ini) if ini is not None else []
            try:
                files = [e for e in client.listdir(nexhen.PAYLOAD_DIR) if not e["dir"]]
            except Exception:
                files = []
            present = {f["name"] for f in files}
            missing = [e["name"] for e in listed if e["name"] not in present]
            if ini is None:
                detail = "payloads.ini was not found yet. %d payload file(s) in %s." % (len(files), nexhen.PAYLOAD_DIR)
                status = "warn"
            else:
                detail = "%d startup entr%s in payloads.ini, %d payload file(s) in %s." % (
                    len(listed), "y" if len(listed) == 1 else "ies", len(files), nexhen.PAYLOAD_DIR,
                )
                status = "pass"
            if missing:
                detail += " Missing files: " + ", ".join(missing[:5]) + "."
            _row(rows, "hen-payloads", "nexHEN payloads.ini", status, detail)
        except Exception as exc:
            _row(rows, "hen-payloads", "nexHEN payloads.ini", "fail", str(exc))

        try:
            text = client.read_text(autoloader.AUTOLOAD_TXT, missing_ok=True)
            if text is None:
                _row(rows, "autoload", "Autoloader autoload.txt", "warn",
                     "Not set up yet. This is fine if you use Payload Manager: the autoloader starts it when there is no autoload.txt. Build one on the Jailbreak page if you want other boot payloads.")
            else:
                entries = autoloader.parse_autoload(text)
                _row(rows, "autoload", "Autoloader autoload.txt", "pass",
                     "Found at %s with %d payload(s)." % (autoloader.AUTOLOAD_TXT, len(entries)))
        except Exception as exc:
            _row(rows, "autoload", "Autoloader autoload.txt", "warn",
                 "Could not read autoload.txt: %s" % exc)
    finally:
        try:
            client.__exit__(None, None, None)
        except Exception:
            pass


def run(cfg):
    started = time.monotonic()
    rows = []
    host = str(cfg.get("host") or "").strip()
    if not host:
        _row(rows, "address", "PS5 address", "fail",
             "No PS5 address is set. Open Settings and enter the IP address of your console.")
        return _result(host, rows, started)

    _row(rows, "address", "PS5 address", "pass", "Testing the console at %s." % host)

    # 1. Service ports (parallel, short timeout). Port 2323 (shsrv) is NOT
    # bare-probed: nexHEN starts a `sh` process for each bare connect. The real
    # shell checks below fill its row.
    ports = {}
    services = []
    for service_id, label, port_key in console.SERVICES:
        port = int(cfg.get(port_key) if isinstance(port_key, str) else port_key)
        services.append((service_id, label, port))
    live = [s for s in services if s[0] != "sh"]
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(live))) as pool:
        live_answers = dict(zip(
            [s[0] for s in live],
            pool.map(lambda s: console.port_open(host, s[2], timeout=1.0), live),
        ))
    sh_row = -1
    sh_label, sh_port = "Shell server", int(cfg.get("sh_port") or 2323)
    for service_id, label, port in services:
        if service_id == "sh":
            sh_label, sh_port = label, port
            sh_row = len(rows)
            rows.append(None)  # filled after the real shell checks below
            continue
        up = live_answers.get(service_id, False)
        ports[service_id] = up
        if up:
            _row(rows, "port-" + service_id, "%s (port %d)" % (label, port), "pass",
                 "Answers on %s:%d." % (host, port))
        else:
            _row(rows, "port-" + service_id, "%s (port %d)" % (label, port), "fail",
                 "No answer on %s:%d." % (host, port))

    # 2. FTP-based checks.
    if ports.get("ftp"):
        _ftp_checks(cfg, rows)
    else:
        _row(rows, "ftp", "FTP login and /data", "skip", "Skipped: the FTP port is closed.")
        _skip_ftp_rows(rows, "the FTP port is closed.")

    # 3. Package installer.
    if ports.get("installer"):
        try:
            state = pkg.get_state(cfg)
            items = [entry for entry in (state.get("items") or []) if isinstance(entry, dict)]
            active = [entry for entry in items if str(entry.get("state")) not in ("done", "error")]
            _row(rows, "pkg", "Package installer /state", "pass",
                 "Queue answers. %d item(s), %d still active." % (len(items), len(active)))
        except Exception as exc:
            _row(rows, "pkg", "Package installer /state", "fail", str(exc))
    else:
        _row(rows, "pkg", "Package installer /state", "skip",
             "Skipped: the PKG installer port is closed.")

    # 4. Shell server (shsrv). The real `ps` and `df` calls are also the port check.
    try:
        procs = shell.list_processes(cfg)
        ports["sh"] = True
        rows[sh_row] = {"id": "port-sh", "label": "%s (port %d)" % (sh_label, sh_port),
                        "status": "pass", "detail": "Answers on %s:%d." % (host, sh_port)}
        _row(rows, "sh-ps", "Shell server process list", "pass",
             "shsrv answered. %d processes listed." % len(procs))
    except Exception as exc:
        ports["sh"] = False
        rows[sh_row] = {"id": "port-sh", "label": "%s (port %d)" % (sh_label, sh_port),
                        "status": "fail", "detail": "No answer on %s:%d." % (host, sh_port)}
        _row(rows, "sh-ps", "Shell server process list", "fail", str(exc))
    try:
        out = shell.run(cfg, "df")
        lines = [line for line in out.splitlines() if line.strip()]
        _row(rows, "sh-df", "Free space command (df)", "pass",
             " | ".join(lines[:3])[:260] if lines else "df printed nothing.")
    except Exception as exc:
        _row(rows, "sh-df", "Free space command (df)", "fail", str(exc))

    # 5. Kernel log stream.
    if ports.get("klog"):
        try:
            klog.reader.ensure(cfg)
            deadline = time.time() + 3.0
            state = klog.reader.status(0)
            while time.time() < deadline and not state.get("connected") and not state.get("error"):
                time.sleep(0.15)
                state = klog.reader.status(0)
            if state.get("connected"):
                _row(rows, "klog", "Kernel log stream", "pass",
                     "Connected to %s:%s. %d line(s) in the buffer." % (
                         state.get("host"), state.get("port"), state.get("buffer", 0)))
            else:
                _row(rows, "klog", "Kernel log stream", "fail",
                     state.get("error") or "No connection to the kernel log.")
        except Exception as exc:
            _row(rows, "klog", "Kernel log stream", "fail", str(exc))
    else:
        _row(rows, "klog", "Kernel log stream", "skip",
             "Skipped: the kernel log port is closed.")

    # 6. Store catalog and GitHub access.
    try:
        items = store.load_catalog()
        if not items:
            _row(rows, "store", "Store and GitHub", "fail", "catalog.json has no items.")
        else:
            release = store.latest_release(items[0])
            _row(rows, "store", "Store and GitHub", "pass",
                 "%d catalog items. GitHub answers: %s %s." % (len(items), items[0].get("name"), release.get("tag")))
    except Exception as exc:
        _row(rows, "store", "Store and GitHub", "fail", str(exc))

    return _result(host, rows, started)


SAFE_TEST_ROOT = "/data"


def _listing_names(entries):
    """Return sorted names for a listing; folders get a trailing slash."""
    return sorted((e["name"] + "/") if e["dir"] else e["name"] for e in entries)


SAFE_TEST_NAME = "ps5-aio-studio-selftest-"
SAFE_TEST_FILES = ("test.bin", "renamed.bin")


def _remove_old_test_folders(client, rows):
    """Remove test folders left by an earlier run that stopped before cleanup.

    Only folders with the test name prefix are used, and only when they hold
    nothing but the two test file names. Any other folder is left alone.
    """
    try:
        entries = client.listdir(SAFE_TEST_ROOT)
    except Exception:
        return
    removed = []
    kept = []
    for entry in entries:
        if not entry["dir"] or not entry["name"].startswith(SAFE_TEST_NAME):
            continue
        try:
            inside = client.listdir(entry["path"])
            if any(item["dir"] or item["name"] not in SAFE_TEST_FILES for item in inside):
                kept.append(entry["name"])
                continue
            for item in inside:
                client.delete(item["path"])
            client.delete(entry["path"], is_dir=True)
            removed.append(entry["name"])
        except Exception:
            kept.append(entry["name"])
    if removed:
        _row(rows, "leftovers", "Old test folders removed", "pass",
             "Removed %d test folder(s) from an earlier run that did not finish." % len(removed))
    if kept:
        _row(rows, "leftovers", "Old test folders removed", "warn",
             "Kept test folder(s) with other files inside: %s." % ", ".join(kept[:5]))


def run_safe_write(cfg):
    """Safe write test: add one small test file in its own folder under /data,
    read it back, rename it, delete it and remove the folder. Then check that
    /data has the same entries as before. No other PS5 file is touched.
    """
    started = time.monotonic()
    rows = []
    host = str(cfg.get("host") or "").strip()
    clean = False

    def finish():
        out = _result(host, rows, started)
        out["title"] = "Safe write test"
        out["clean"] = clean
        return out

    if not host:
        _row(rows, "address", "PS5 address", "fail",
             "No PS5 address is set. Open Settings and enter the IP address of your console.")
        return finish()
    _row(rows, "address", "PS5 address", "pass", "Testing the console at %s." % host)

    client = ftpclient.PS5FTP(cfg)
    try:
        client.__enter__()
    except Exception as exc:
        _row(rows, "ftp", "FTP login", "fail", str(exc))
        return finish()

    try:
        _remove_old_test_folders(client, rows)
        try:
            before = client.listdir(SAFE_TEST_ROOT)
        except Exception as exc:
            _row(rows, "snapshot", "/data before the test", "fail", "Cannot list /data: %s" % exc)
            return finish()
        before_names = _listing_names(before)
        _row(rows, "snapshot", "/data before the test", "pass",
             "/data has %d item(s). This list is kept for the check at the end." % len(before_names))

        taken = {e["name"] for e in before}
        token = time.strftime("%Y%m%d-%H%M%S") + "-" + os.urandom(3).hex()
        name = SAFE_TEST_NAME + token
        folder = SAFE_TEST_ROOT + "/" + name
        file1 = folder + "/test.bin"
        file2 = folder + "/renamed.bin"
        data = b"PS5-AIO-Studio safe write test " + token.encode("ascii") + b"\n" + os.urandom(8192)

        created = False
        if name in taken:
            _row(rows, "mkdir", "Create test folder", "fail",
                 "A folder named %s is already in /data. Nothing was written." % name)
        else:
            try:
                client.makedirs(folder)
                created = True
                _row(rows, "mkdir", "Create test folder", "pass",
                     "Created %s. The test uses only this folder." % folder)
            except Exception as exc:
                _row(rows, "mkdir", "Create test folder", "fail", "Could not create %s: %s" % (folder, exc))

        if created:
            try:
                client.write_bytes(file1, data, atomic=False)
                size = client.remote_size(file1)
                if size != len(data):
                    raise RuntimeError("The PS5 reports %s bytes, expected %d." % (size, len(data)))
                _row(rows, "upload", "Upload test file", "pass",
                     "Uploaded %d bytes to %s. The PS5 reports the same size." % (len(data), file1))
            except Exception as exc:
                _row(rows, "upload", "Upload test file", "fail", str(exc))
            else:
                try:
                    back = client.download_bytes(file1, limit=len(data) + 16)
                    if back != data:
                        raise RuntimeError("The file read back is different (%d bytes)." % len(back))
                    _row(rows, "read", "Read back and compare", "pass",
                         "Read back %d bytes. The file is the same." % len(back))
                except Exception as exc:
                    _row(rows, "read", "Read back and compare", "fail", str(exc))
                try:
                    client.rename(file1, file2)
                    names = {e["name"] for e in client.listdir(folder)}
                    if names != {"renamed.bin"}:
                        raise RuntimeError("The folder has: %s." % (", ".join(sorted(names)) or "nothing"))
                    _row(rows, "rename", "Rename test file", "pass", "Renamed test.bin to renamed.bin.")
                except Exception as exc:
                    _row(rows, "rename", "Rename test file", "fail", str(exc))
                try:
                    for entry in client.listdir(folder):
                        client.delete(entry["path"], is_dir=entry["dir"])
                    names = {e["name"] for e in client.listdir(folder)}
                    if names:
                        raise RuntimeError("Files left in the test folder: %s." % ", ".join(sorted(names)))
                    _row(rows, "delete", "Delete test file", "pass",
                         "Deleted the test file. The test folder is empty.")
                except Exception as exc:
                    _row(rows, "delete", "Delete test file", "fail", str(exc))

        cleaned = False
        if created:
            try:
                for entry in client.listdir(folder):
                    client.delete(entry["path"], is_dir=entry["dir"])
                client.delete(folder, is_dir=True)
                if any(e["name"] == name for e in client.listdir(SAFE_TEST_ROOT)):
                    raise RuntimeError("%s is still in /data." % name)
                cleaned = True
                _row(rows, "cleanup", "Remove the test folder", "pass",
                     "Removed %s and everything in it." % folder)
            except Exception as exc:
                _row(rows, "cleanup", "Remove the test folder", "fail",
                     "Could not remove %s: %s" % (folder, exc))
        else:
            cleaned = True
            _row(rows, "cleanup", "Remove the test folder", "pass",
                 "The test folder was not created, so there was nothing to remove.")

        try:
            after = client.listdir(SAFE_TEST_ROOT)
            after_names = _listing_names(after)
            added = [n for n in after_names if n not in before_names]
            removed = [n for n in before_names if n not in after_names]
            if added or removed:
                parts = []
                if added:
                    parts.append("new: " + ", ".join(added[:8]))
                if removed:
                    parts.append("gone: " + ", ".join(removed[:8]))
                _row(rows, "after", "/data after the test (same as before)", "fail",
                     "/data is different from before (%s)." % "; ".join(parts))
            else:
                clean = bool(cleaned)
                _row(rows, "after", "/data after the test (same as before)", "pass",
                     "/data has the same %d item(s) as before. Nothing from the test is left." % len(after_names))
        except Exception as exc:
            _row(rows, "after", "/data after the test (same as before)", "fail",
                 "Cannot list /data again: %s" % exc)
    finally:
        try:
            client.__exit__(None, None, None)
        except Exception:
            pass
    return finish()
