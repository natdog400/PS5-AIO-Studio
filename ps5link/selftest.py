"""Full live test of the PS5 connection and the toolkit's features.

`run(cfg)` checks each service and feature in turn and returns one row per
check: pass, fail, warn or skip. It never raises for a PS5 problem; the UI
shows the rows as the test report.
"""

import concurrent.futures
import time

from . import autoloader, console, ftpclient, klog, nexhen, pkg, shell, store


def _row(rows, cid, label, status, detail):
    rows.append({"id": cid, "label": label, "status": status, "detail": str(detail)})


def _result(host, rows, started):
    return {
        "ok": True,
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
        ("ftp", "FTP login and /data"),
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
                     "Not set up yet. Build it on the Jailbreak page. Without it, the autoloader starts Payload Manager.")
            else:
                entries = autoloader.parse_autoload(text)
                _row(rows, "autoload", "Autoloader autoload.txt", "pass",
                     "Found at %s with %d payload(s)." % (autoloader.AUTOLOAD_TXT, len(entries)))
        except Exception as exc:
            _row(rows, "autoload", "Autoloader autoload.txt", "warn",
                 "Could not read autoload.txt: %s" % exc)
    finally:
        client.__exit__(None, None, None)


def run(cfg):
    started = time.monotonic()
    rows = []
    host = str(cfg.get("host") or "").strip()
    if not host:
        _row(rows, "address", "PS5 address", "fail",
             "No PS5 address is set. Open Settings and enter the IP address of your console.")
        return _result(host, rows, started)

    _row(rows, "address", "PS5 address", "pass", "Testing the console at %s." % host)

    # 1. Service ports (parallel, short timeout).
    ports = {}
    services = []
    for service_id, label, port_key in console.SERVICES:
        port = int(cfg.get(port_key) if isinstance(port_key, str) else port_key)
        services.append((service_id, label, port))
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(services))) as pool:
        answers = list(pool.map(lambda s: console.port_open(host, s[2], timeout=1.0), services))
    for (service_id, label, port), up in zip(services, answers):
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

    # 4. Shell server (shsrv).
    if ports.get("sh"):
        try:
            procs = shell.list_processes(cfg)
            _row(rows, "sh-ps", "Shell server process list", "pass",
                 "shsrv answered. %d processes listed." % len(procs))
        except Exception as exc:
            _row(rows, "sh-ps", "Shell server process list", "fail", str(exc))
        try:
            out = shell.run(cfg, "df")
            lines = [line for line in out.splitlines() if line.strip()]
            _row(rows, "sh-df", "Free space command (df)", "pass",
                 " | ".join(lines[:3])[:260] if lines else "df printed nothing.")
        except Exception as exc:
            _row(rows, "sh-df", "Free space command (df)", "fail", str(exc))
    else:
        _row(rows, "sh-ps", "Shell server process list", "skip",
             "Skipped: the shell server port is closed.")
        _row(rows, "sh-df", "Free space command (df)", "skip",
             "Skipped: the shell server port is closed.")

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
