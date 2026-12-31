"""Watch the PS5 shell server (shsrv) and log why it stops answering.

On nexHEN each TCP connect to port 2323 starts a short `sh` process on the PS5.
Leaked `sh` processes fill the PS5 pipe memory (kern.ipc.maxpipekva) and stop
shsrv from answering. This job sends one real `ps` command over shsrv at each
tick and writes one JSON line per sample: time, delay, error, process count,
`sh` and `shsrv` rows, and new kernel log lines about pipe memory or shsrv.

The leak test opens a few bare TCP connections to port 2323 on purpose, then
counts the `sh` processes before and after. It shows if shsrv on the PS5 leaks
a `sh` process for each connection. It can stall shsrv until a PS5 reboot.
"""

import json
import os
import socket
import threading
import time

from . import klog, payloads, settings, shell

MIN_INTERVAL = 15
MAX_INTERVAL = 600
DEFAULT_INTERVAL = 60
LOG_PREFIX = "shell-watch-"
MAX_RECORDS = 200
ALERT_MAX = 20
RESTART_COOLDOWN = 600
MAX_RESTART_BYTES = 64 * 1024 * 1024
# Kernel log lines that point at the cause (case-insensitive substrings).
KLOG_STRONG = (
    "maxpipekva", "cannot allocate memory", "telnet_ev_data", "out of memory",
    "cannot fork", "can't fork", "no more processes", "pipe memory",
)
KLOG_BAD = ("cannot", "can't", "failed", "failure", "error", "exceeded", "timeout", "refused", "denied")


class ShellwatchError(Exception):
    pass


_lock = threading.RLock()
_stop = threading.Event()
_thread = None
_job = {
    "active": False, "interval": DEFAULT_INTERVAL, "started": 0, "startedText": "",
    "samples": 0, "errors": 0, "last": None, "file": "", "message": "", "error": "",
    "autoRestart": False, "alerts": [], "lastAlert": None, "alertCount": 0,
    "restarts": 0, "lastRestart": None,
}
_records = []
_watch = {"cfg": None}
_last_klog = {"seq": 0, "host": ""}
_pending_klog = []
_restart_state = {"lastAttempt": 0.0}


def _now_text():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _base(cmd):
    return str(cmd or "").replace("\\", "/").rsplit("/", 1)[-1].lower()


def _is_sh(cmd):
    return _base(cmd) == "sh"


def _is_shsrv(cmd):
    base = _base(cmd)
    return base == "shsrv" or (base.startswith("shsrv") and base.endswith((".elf", ".bin", ".self")))


def _log_dir():
    return os.path.join(settings.DATA_DIR, "logs")


def _new_file(prefix=LOG_PREFIX):
    folder = _log_dir()
    os.makedirs(folder, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = "%s%s.jsonl" % (prefix, stamp)
    bump = 1
    while os.path.exists(os.path.join(folder, name)):
        bump += 1
        name = "%s%s-%d.jsonl" % (prefix, stamp, bump)
    with open(os.path.join(folder, name), "a", encoding="utf-8"):
        pass
    return name


def _append(name, record):
    if not name:
        return
    folder = _log_dir()
    os.makedirs(folder, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with open(os.path.join(folder, name), "a", encoding="utf-8") as f:
        f.write(line)


def _is_klog_hit(text):
    low = str(text or "").lower()
    if any(word in low for word in KLOG_STRONG):
        return True
    # Routine lines like "[shsrv.elf] serve_sh: calling elfldr_spawn" are not
    # hits. Keep a shsrv line only when it reports a problem.
    return "shsrv" in low and any(word in low for word in KLOG_BAD)


def _klog_new_hits():
    """Return new kernel log lines since the last call that point at the cause."""
    try:
        state = klog.reader.status(_last_klog["seq"])
    except Exception:
        return []
    last = state.get("last")
    if isinstance(last, int):
        _last_klog["seq"] = last
    hits = []
    for line in state.get("lines") or []:
        text = str(line.get("text") or "")
        if _is_klog_hit(text):
            hits.append("[%s] %s" % (line.get("t") or "", text))
    return hits[-20:]


def _collect_klog():
    """Keep new kernel log hits between samples, so a short buffer cannot hide them."""
    hits = _klog_new_hits()
    if not hits:
        return
    with _lock:
        _pending_klog.extend(hits)
        if len(_pending_klog) > 60:
            del _pending_klog[:-60]


def _take_klog_hits():
    hits = _klog_new_hits()
    with _lock:
        out = _pending_klog + hits
        _pending_klog.clear()
    return out[-30:]


def _sh_list(rows):
    return ["%s:%s" % (r.get("pid"), r.get("state")) for r in rows if _is_sh(r.get("cmd"))][:40]


def sample(cfg):
    """Run one real shsrv `ps` call and return one log record (no job state)."""
    started = time.monotonic()
    rows = []
    ok = False
    error = ""
    try:
        rows = shell.list_processes(cfg)
        ok = True
    except Exception as exc:
        error = str(exc) or exc.__class__.__name__
    ms = int((time.monotonic() - started) * 1000)
    sh_rows = [r for r in rows if _is_sh(r.get("cmd"))]
    srv_rows = [r for r in rows if _is_shsrv(r.get("cmd"))]
    return {
        "kind": "sample",
        "time": _now_text(),
        "ok": ok,
        "ms": ms,
        "error": error[:300],
        "processes": len(rows),
        "shCount": len(sh_rows),
        "sh": _sh_list(rows),
        "shsrvCount": len(srv_rows),
        "klog": _take_klog_hits(),
    }


def _make_alert(record, auto_restart):
    return {
        "kind": "alert", "time": record.get("time") or _now_text(),
        "error": record.get("error") or "", "processes": int(record.get("processes") or 0),
        "shCount": int(record.get("shCount") or 0), "sh": list(record.get("sh") or []),
        "shsrvCount": int(record.get("shsrvCount") or 0), "klog": list(record.get("klog") or []),
        "autoRestart": bool(auto_restart), "restart": None,
    }


def _find_shsrv_payload():
    """Find a local shsrv payload in the PC library (no download)."""
    folder = os.path.join(settings.DATA_DIR, "payloads")
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return ""
    for name in names:
        low = name.lower()
        if low.startswith("shsrv") and low.endswith(".elf"):
            path = os.path.join(folder, name)
            if os.path.isfile(path):
                return path
    return ""


def _restart_shsrv(cfg):
    path = _find_shsrv_payload()
    if not path:
        return {
            "attempted": False, "ok": False, "file": "",
            "message": "No shsrv payload (.elf) is in the PC payload library (data/payloads). "
                       "Nothing was sent and nothing was downloaded.",
            "alert": "No local shsrv payload (.elf) in data/payloads. Nothing was sent and nothing was downloaded. "
                     "Copy one there to let the watch start shsrv again.",
        }
    name = os.path.basename(path)
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_RESTART_BYTES + 1)
    except OSError as exc:
        return {"attempted": True, "ok": False, "file": name,
                "message": "Cannot read %s: %s" % (name, exc)}
    if not data:
        return {"attempted": True, "ok": False, "file": name,
                "message": "%s is empty. It was not sent." % name}
    if len(data) > MAX_RESTART_BYTES:
        return {"attempted": True, "ok": False, "file": name,
                "message": "%s is larger than 64 MB. It was not sent." % name}
    try:
        payloads.send(cfg, data)
    except Exception as exc:
        return {"attempted": True, "ok": False, "file": name,
                "message": "Could not send %s to the ELF loader: %s" % (name, exc)}
    return {"attempted": True, "ok": True, "file": name,
            "message": "Sent %s (%d bytes) to the ELF loader to start shsrv again." % (name, len(data))}


def _try_restart(cfg, alert):
    """Start shsrv again once per cooldown after a failed sample. Returns a restart record or None."""
    with _lock:
        now = time.monotonic()
        last = _restart_state.get("lastAttempt") or 0.0
        if last and now - last < RESTART_COOLDOWN:
            return None
        _restart_state["lastAttempt"] = now
    result = _restart_shsrv(cfg)
    restart = {
        "kind": "restart", "time": _now_text(), "ok": bool(result.get("ok")),
        "attempted": bool(result.get("attempted")), "file": result.get("file") or "",
        "message": result.get("message") or "",
    }
    if alert is not None:
        alert["restart"] = {
            "attempted": restart["attempted"], "ok": restart["ok"],
            "file": restart["file"],
            "message": result.get("alert") or restart["message"],
        }
    return restart


def restart_now(cfg, confirm=False):
    """Send the local shsrv payload to the ELF loader on demand (no download, no bare probe).

    A manual restart uses the same local file and the same cooldown as the auto-restart,
    so the PC does not send shsrv twice in a short time. Returns {attempted, ok, file,
    message, logFile}.
    """
    cfg = dict(cfg or {})
    host = str(cfg.get("host") or "").strip()
    if not host:
        raise ShellwatchError("No PS5 address is set. Open Settings and enter the IP address of your console.")
    if not confirm:
        raise ShellwatchError("Restarting shsrv needs confirm: true. Nothing was sent.")
    path = _find_shsrv_payload()
    if not path:
        return {
            "attempted": False, "ok": False, "file": "",
            "message": "No shsrv payload (.elf) is in the PC payload library (data/payloads). "
                       "Nothing was sent and nothing was downloaded.",
            "logFile": "",
        }
    with _lock:
        now = time.monotonic()
        last = _restart_state.get("lastAttempt") or 0.0
        left = int(RESTART_COOLDOWN - (now - last)) if last and now - last < RESTART_COOLDOWN else 0
        if left > 0:
            return {
                "attempted": False, "ok": False, "file": os.path.basename(path),
                "message": "shsrv was sent to the console less than %d s ago. Nothing was sent. "
                           "Try again in %d s." % (RESTART_COOLDOWN, max(1, left)),
                "logFile": "",
            }
        _restart_state["lastAttempt"] = now
    result = _restart_shsrv(cfg)
    restart = {
        "kind": "restart", "time": _now_text(), "ok": bool(result.get("ok")),
        "attempted": bool(result.get("attempted")), "file": result.get("file") or "",
        "message": result.get("message") or "", "manual": True,
    }
    log_name = ""
    with _lock:
        if _job.get("active") and _job.get("file"):
            log_name = _job["file"]
    if not log_name:
        try:
            log_name = _new_file(LOG_PREFIX)
        except OSError:
            log_name = ""
    if log_name:
        _record_restart(log_name, restart)
    return {
        "attempted": bool(result.get("attempted")), "ok": bool(result.get("ok")),
        "file": result.get("file") or "", "message": restart["message"],
        "logFile": log_name,
    }


def _record_alert(file_name, alert):
    with _lock:
        try:
            _append(file_name, alert)
        except OSError as exc:
            _job["error"] = "Cannot write the watch log: %s" % exc
        _job["alertCount"] = int(_job.get("alertCount") or 0) + 1
        _job["lastAlert"] = dict(alert)
        alerts = list(_job.get("alerts") or [])
        alerts.append(dict(alert))
        _job["alerts"] = alerts[-ALERT_MAX:]
        _records.append(alert)
        if len(_records) > MAX_RECORDS:
            del _records[:-MAX_RECORDS]


def _record_restart(file_name, restart):
    with _lock:
        try:
            _append(file_name, restart)
        except OSError as exc:
            _job["error"] = "Cannot write the watch log: %s" % exc
        if restart.get("attempted"):
            _job["restarts"] = int(_job.get("restarts") or 0) + 1
            _job["lastRestart"] = dict(restart)
        _records.append(restart)
        if len(_records) > MAX_RECORDS:
            del _records[:-MAX_RECORDS]


def _tick(file_name):
    with _lock:
        cfg = dict(_watch["cfg"] or {})
        auto_restart = bool(_job.get("autoRestart"))
    record = sample(cfg)
    alert = None
    restart = None
    if not record["ok"]:
        alert = _make_alert(record, auto_restart)
        if auto_restart:
            restart = _try_restart(cfg, alert)
    with _lock:
        try:
            _append(file_name, record)
        except OSError as exc:
            _job["error"] = "Cannot write the watch log: %s" % exc
        _job["samples"] = int(_job.get("samples") or 0) + 1
        n = _job["samples"]
        if record["ok"]:
            _job["message"] = "Sample %d: shell answered in %d ms. %d process(es), %d sh." % (
                n, record["ms"], record["processes"], record["shCount"])
        else:
            _job["errors"] = int(_job.get("errors") or 0) + 1
            _job["error"] = record["error"]
            _job["message"] = "Sample %d: the shell server failed. Stall alert recorded. %s" % (
                n, record["error"])
        _job["last"] = record
        _records.append(record)
        if len(_records) > MAX_RECORDS:
            del _records[:-MAX_RECORDS]
    if alert is not None:
        _record_alert(file_name, alert)
    if restart is not None:
        _record_restart(file_name, restart)


def _loop(file_name):
    try:
        while not _stop.is_set():
            try:
                _tick(file_name)
            except Exception as exc:  # keep the thread alive
                with _lock:
                    _job["error"] = str(exc)
                    _job["message"] = "The shell watch failed. It tries again."
            with _lock:
                interval = int(_job.get("interval") or DEFAULT_INTERVAL)
            deadline = time.monotonic() + interval
            while not _stop.is_set():
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                if _stop.wait(min(1.0, left)):
                    break
                _collect_klog()
    finally:
        with _lock:
            was_active = bool(_job["active"])
            _job["active"] = False
            _watch["cfg"] = None
            if was_active:
                _job["message"] = "Shell watch stopped. %d sample(s), %d error(s)." % (
                    int(_job.get("samples") or 0), int(_job.get("errors") or 0))


def _job_public():
    with _lock:
        job = dict(_job)
        job["last"] = dict(job["last"]) if isinstance(job.get("last"), dict) else None
        job["alerts"] = [dict(a) for a in (job.get("alerts") or [])]
        job["lastAlert"] = dict(job["lastAlert"]) if isinstance(job.get("lastAlert"), dict) else None
        job["lastRestart"] = dict(job["lastRestart"]) if isinstance(job.get("lastRestart"), dict) else None
        records = [dict(r) for r in _records[-20:]]
    return job, records


def reset():
    """Forget the job state, records and file (tests only)."""
    global _thread
    _stop.set()
    with _lock:
        _job.update({
            "active": False, "interval": DEFAULT_INTERVAL, "started": 0, "startedText": "",
            "samples": 0, "errors": 0, "last": None, "file": "", "message": "", "error": "",
            "autoRestart": False, "alerts": [], "lastAlert": None, "alertCount": 0,
            "restarts": 0, "lastRestart": None,
        })
        _restart_state["lastAttempt"] = 0.0
        _records.clear()
        _watch["cfg"] = None
        _last_klog.update({"seq": 0, "host": ""})
        _pending_klog.clear()
        _thread = None


def _klog_keywords(text):
    low = str(text or "").lower()
    found = [word for word in KLOG_STRONG if word in low]
    if found:
        return found
    if "shsrv" in low:
        return [word for word in KLOG_BAD if word in low][:2]
    return []


def _summary_verdict(s, last_ok):
    if not s["samples"]:
        return "No samples yet. Start the watch to watch the shell server."
    parts = []
    if s["errors"]:
        f = s["firstFailure"] or {}
        parts.append("%d of %d sample(s) failed. The first failure was at %s: %s." % (
            s["errors"], s["samples"], f.get("time") or "?", f.get("error") or "no error text"))
    else:
        parts.append("All %d sample(s) answered." % s["samples"])
    sh = s["shCount"]
    if sh["first"] is not None:
        if s["shGrew"]:
            parts.append("The sh count grew from %d to %d (max %d)." % (sh["first"], sh["last"], sh["max"]))
        elif sh["last"] == sh["first"]:
            parts.append("The sh count stayed at %d." % sh["last"])
        else:
            parts.append("The sh count went from %d to %d." % (sh["first"], sh["last"]))
    if s["shsrvChanged"]:
        parts.append("The shsrv count changed.")
    if s["klogHits"]:
        parts.append("%d kernel log hit(s) about pipe memory or shsrv." % s["klogHits"])
    if s.get("alerts"):
        parts.append("%d stall alert(s) and %d shsrv restart(s) recorded." % (
            s["alerts"], int(s.get("restarts") or 0)))
    if s["errors"]:
        parts.append("The shell answered again at the last sample." if last_ok
                     else "The shell was still failing at the last sample.")
    return " ".join(parts)


def summarize(records):
    """Build a short summary of watch records to find the stall at a glance.

    Only `kind: sample` records count for the shell trend. `leak` records are
    counted in `leaks` and skipped.
    """
    samples = []
    leaks = 0
    alerts = 0
    restarts = 0
    for r in records or []:
        if not isinstance(r, dict):
            continue
        if r.get("kind") == "leak":
            leaks += 1
        elif r.get("kind") == "alert":
            alerts += 1
        elif r.get("kind") == "restart":
            restarts += 1
        elif r.get("kind", "sample") == "sample":
            samples.append(r)
    ok = len([r for r in samples if r.get("ok")])
    first_bad = next((r for r in samples if not r.get("ok")), None)
    failure = None
    if first_bad is not None:
        failure = {
            "time": first_bad.get("time") or "",
            "error": first_bad.get("error") or "",
            "shCount": int(first_bad.get("shCount") or 0),
            "processes": int(first_bad.get("processes") or 0),
            "sh": list(first_bad.get("sh") or []),
            "klog": list(first_bad.get("klog") or []),
        }
    sh = [int(r.get("shCount") or 0) for r in samples]
    srv = [int(r.get("shsrvCount") or 0) for r in samples]
    hits = 0
    keywords = []
    for r in samples:
        for hit in r.get("klog") or []:
            hits += 1
            for word in _klog_keywords(hit):
                if word not in keywords:
                    keywords.append(word)
    summary = {
        "samples": len(samples),
        "ok": ok,
        "errors": len(samples) - ok,
        "leaks": leaks,
        "alerts": alerts,
        "restarts": restarts,
        "firstTime": (samples[0].get("time") or "") if samples else "",
        "lastTime": (samples[-1].get("time") or "") if samples else "",
        "firstFailure": failure,
        "shCount": {
            "first": sh[0] if sh else None,
            "last": sh[-1] if sh else None,
            "max": max(sh) if sh else None,
        },
        "shGrew": bool(sh) and sh[-1] > sh[0],
        "shsrvChanged": bool(srv) and srv[0] != srv[-1],
        "klogHits": hits,
        "klogKeywords": keywords[:10],
    }
    summary["verdict"] = _summary_verdict(summary, bool(samples and samples[-1].get("ok")))
    return summary


def status():
    job, records = _job_public()
    with _lock:
        summary = summarize(_records)
    payload = _find_shsrv_payload()
    return {
        "ok": True, "job": job, "records": records, "summary": summary,
        "limits": {"min": MIN_INTERVAL, "max": MAX_INTERVAL, "default": DEFAULT_INTERVAL},
        "canRestart": bool(payload), "restartFile": os.path.basename(payload) if payload else "",
    }


def start(cfg, interval=DEFAULT_INTERVAL):
    """Start one background watch. It keeps one thread only."""
    cfg = dict(cfg or {})
    host = str(cfg.get("host") or "").strip()
    if not host:
        raise ShellwatchError("No PS5 address is set. Open Settings and enter the IP address of your console.")
    try:
        interval = int(interval)
    except (TypeError, ValueError):
        interval = DEFAULT_INTERVAL
    interval = max(MIN_INTERVAL, min(MAX_INTERVAL, interval))
    global _thread
    with _lock:
        if _job["active"] and _thread is not None and _thread.is_alive():
            job, records = _job_public()
            return {"ok": True, "job": job, "records": records,
                    "message": "The shell watch is already running."}
        name = _new_file()
        _stop.clear()
        _records.clear()
        _pending_klog.clear()
        _restart_state["lastAttempt"] = 0.0
        _last_klog["seq"] = 0
        _last_klog["host"] = host
        try:
            klog.reader.ensure(cfg)
            seen = klog.reader.status(0)
            if isinstance(seen.get("last"), int):
                _last_klog["seq"] = seen["last"]
        except Exception:
            pass
        _watch["cfg"] = cfg
        _job.update({
            "active": True, "interval": interval, "started": int(time.time()),
            "startedText": _now_text(), "samples": 0, "errors": 0, "last": None,
            "file": name, "message": "The shell watch is starting.", "error": "", "host": host,
            "autoRestart": bool(cfg.get("shellwatch_auto_restart")),
            "alerts": [], "lastAlert": None, "alertCount": 0,
            "restarts": 0, "lastRestart": None,
        })
        thread = threading.Thread(target=_loop, args=(name,), name="shell-watch", daemon=True)
        _thread = thread
        thread.start()
    job, records = _job_public()
    return {
        "ok": True, "job": job, "records": records,
        "message": "Shell watch started. It calls shsrv once every %d s and writes data/logs/%s." % (interval, name),
    }


def stop():
    """Stop the watch and keep the log file for download."""
    global _thread
    with _lock:
        thread = _thread
        was = bool(_job["active"])
    _stop.set()
    if thread is not None and thread.is_alive() and thread is not threading.current_thread():
        thread.join(timeout=15.0)
    with _lock:
        if was and _job["active"] and (thread is None or not thread.is_alive()):
            _job["active"] = False
            _watch["cfg"] = None
            _job["message"] = "Shell watch stopped."
        _restart_state["lastAttempt"] = 0.0
        _thread = None if _thread is None or not _thread.is_alive() else _thread
    job, records = _job_public()
    return {"ok": True, "job": job, "records": records, "message": job.get("message") or "Shell watch stopped."}


def _leak_message(result, count):
    if result.get("afterSh") is None:
        if result.get("beforeSh") is None:
            return "The shell server did not answer before the test, so no connect was made."
        return ("After the bare connect(s) the shell server did not answer. That is the stall. "
                "Reboot the PS5 to clear it.")
    before, after = result["beforeSh"], result["afterSh"]
    delta = result["delta"]
    if delta and delta > 0:
        return ("%d bare connect(s) left %d new sh process(es) (%d before, %d after). "
                "This points at shsrv/nexHEN on the PS5. Reboot the PS5 to clear them." % (
                    result["connects"], delta, before, after))
    if delta and delta < 0:
        return ("sh count went down (%d before, %d after) after %d connect(s). Old sh processes may have "
                "exited. Try again." % (before, after, result["connects"]))
    return ("No new sh process after %d bare connect(s) (%d before, %d after). One leak test may be too "
            "small, or the stall has another cause. Watch the kernel log during a stall." % (
                result["connects"], before, after))


def leak_test(cfg, count=10):
    """Open `count` bare TCP connections to shsrv, then count `sh` rows.

    Only KILL-free reads are made: one `ps` before, `count` connects that send
    no data, and one `ps` after. On nexHEN this can leave `sh` processes behind
    and stop shsrv from answering until a PS5 reboot.
    """
    cfg = dict(cfg or {})
    host = str(cfg.get("host") or "").strip()
    if not host:
        raise ShellwatchError("No PS5 address is set. Open Settings and enter the IP address of your console.")
    port = int(cfg.get("sh_port") or 2323)
    try:
        count = int(count)
    except (TypeError, ValueError):
        count = 10
    count = max(1, min(30, count))
    result = {
        "kind": "leak", "time": _now_text(), "ok": True, "connects": 0,
        "connectErrors": [], "beforeSh": None, "afterSh": None, "delta": None,
        "beforeShList": [], "afterShList": [], "error": "", "klog": [],
    }
    try:
        before = shell.list_processes(cfg)
    except Exception as exc:
        result["ok"] = False
        result["error"] = "The baseline process list failed: %s" % exc
        result["message"] = _leak_message(result, count)
        return _leak_finish(result)
    before_sh = [r for r in before if _is_sh(r.get("cmd"))]
    result["beforeSh"] = len(before_sh)
    result["beforeShList"] = _sh_list(before)
    for _ in range(count):
        try:
            sock = socket.create_connection((host, port), timeout=2.0)
            result["connects"] += 1
            try:
                sock.close()
            except OSError:
                pass
        except OSError as exc:
            result["connectErrors"].append(str(exc))
        time.sleep(0.05)
    time.sleep(1.5)
    try:
        after = shell.list_processes(cfg)
        after_sh = [r for r in after if _is_sh(r.get("cmd"))]
        result["afterSh"] = len(after_sh)
        result["afterShList"] = _sh_list(after)
        result["delta"] = len(after_sh) - len(before_sh)
    except Exception as exc:
        result["ok"] = False
        result["error"] = "The process list after the test failed: %s" % exc
    result["message"] = _leak_message(result, count)
    return _leak_finish(result)


def _leak_finish(result):
    result["klog"] = _take_klog_hits()
    with _lock:
        name = _job.get("file") if _job.get("active") else ""
        if not name:
            try:
                name = _new_file(LOG_PREFIX + "leak-")
            except OSError:
                name = ""
        if name:
            try:
                _append(name, result)
            except OSError:
                name = ""
            else:
                _job["file"] = name
                if _job.get("active"):
                    _records.append(result)
                    if len(_records) > MAX_RECORDS:
                        del _records[:-MAX_RECORDS]
    result["file"] = name
    return result
