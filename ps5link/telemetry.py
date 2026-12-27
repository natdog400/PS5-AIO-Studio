"""Telemetry history from ps5-exporter, saved in data/telemetry.json.

Each sample is a small row of the console state at one moment: hottest
temperature, fan duty, CPU load, power, FPS and the running game title.
The module reads ps5-exporter (port 9100) through ps5link.monitor, keeps the
newest MAX_SAMPLES rows (at most KEEP_HOURS old), and can show the history as
JSON or as Prometheus text for a dashboard scrape.
"""

import json
import os
import stat
import tempfile
import threading
import time

from . import monitor, settings

MAX_SAMPLES = 1440
KEEP_HOURS = 24
VERSION = 1
METRICS = ("hottest", "fan", "cpu", "power", "fps")
_lock = threading.Lock()


class TelemetryError(Exception):
    pass


def _path():
    return os.path.join(settings.DATA_DIR, "telemetry.json")


def _flag(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if num != num or num in (float("inf"), float("-inf")):
        return None
    return round(num, 2)


def _sample_row(data, now):
    hot = data.get("hottest")
    if isinstance(hot, dict):
        hot = hot.get("celsius")
    return {
        "t": int(now),
        "hottest": _flag(hot),
        "fan": _flag(data.get("fanPercent")),
        "cpu": _flag(data.get("cpuAvgPercent")),
        "power": _flag(data.get("powerWatts")),
        "fps": _flag(data.get("fps")),
        "game": str(data.get("gameTitleId") or "")[:32],
    }


def _load():
    try:
        with open(_path(), "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return []
    rows = raw.get("samples") if isinstance(raw, dict) else None
    if not isinstance(rows, list):
        return []
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            t = int(row.get("t"))
        except (TypeError, ValueError):
            continue
        item = {"t": t, "game": str(row.get("game") or "")[:32]}
        for key in METRICS:
            item[key] = _flag(row.get(key))
        out.append(item)
    out.sort(key=lambda item: item["t"])
    return out


def _save(rows):
    folder = settings.DATA_DIR
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": VERSION, "samples": rows}, f, indent=1)
        os.replace(tmp, _path())
        try:
            os.chmod(_path(), stat.S_IRUSR | stat.S_IWUSR | stat.S_IRGRP | stat.S_IROTH)
        except OSError:
            pass
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _prune(rows, now):
    floor = int(now) - KEEP_HOURS * 3600
    rows = [row for row in rows if row["t"] >= floor]
    if len(rows) > MAX_SAMPLES:
        rows = rows[-MAX_SAMPLES:]
    return rows


def collect(cfg, now=None):
    """Read ps5-exporter once and add the sample to the history file."""
    now = time.time() if now is None else float(now)
    try:
        data = monitor.read(cfg)
    except monitor.MonitorError as exc:
        raise TelemetryError(str(exc)) from exc
    except Exception as exc:
        raise TelemetryError("Cannot read ps5-exporter: %s" % (exc,)) from exc
    if not isinstance(data, dict) or not data.get("online"):
        msg = (data or {}).get("error") if isinstance(data, dict) else ""
        raise TelemetryError(msg or "ps5-exporter did not answer.")
    sample = _sample_row(data, now)
    with _lock:
        rows = _load()
        rows.append(sample)
        rows.sort(key=lambda item: item["t"])
        rows = _prune(rows, now)
        try:
            _save(rows)
        except OSError as exc:
            raise TelemetryError("Cannot save the telemetry history: %s" % (exc,)) from exc
    return {"ok": True, "sample": sample, "count": len(rows), "max": MAX_SAMPLES}


def _stats(rows, key):
    values = [row[key] for row in rows if row.get(key) is not None]
    if not values:
        return None
    return {"min": round(min(values), 2), "max": round(max(values), 2), "avg": round(sum(values) / len(values), 2)}


def history(hours=6, now=None):
    """Samples from the last `hours` hours, oldest first, with simple stats."""
    now = time.time() if now is None else float(now)
    try:
        hours = float(hours)
    except (TypeError, ValueError):
        raise TelemetryError("The time window is not a number.")
    if hours <= 0:
        raise TelemetryError("The time window must be more than 0 hours.")
    hours = min(hours, KEEP_HOURS)
    floor = now - hours * 3600
    with _lock:
        rows = _load()
    rows = [row for row in rows if row["t"] >= floor and row["t"] <= now + 60]
    return {
        "ok": True,
        "hours": hours,
        "samples": rows,
        "stats": {key: _stats(rows, key) for key in ("hottest", "fan", "cpu", "power")},
        "count": len(rows),
    }


def clear():
    with _lock:
        try:
            _save([])
        except OSError as exc:
            raise TelemetryError("Cannot clear the telemetry history: %s" % (exc,)) from exc
    return {"ok": True, "message": "Telemetry history cleared."}


def _fmt(value):
    text = ("%.2f" % float(value)).rstrip("0").rstrip(".")
    return text or "0"


def prometheus(hours=24, now=None):
    """The latest samples as Prometheus text (no labels)."""
    data = history(hours=hours, now=now)
    rows = data["samples"]
    latest = rows[-1] if rows else None
    lines = []
    specs = (
        ("hottest", "ps5_aio_studio_hottest_celsius", "Hottest console sensor temperature in Celsius."),
        ("fan", "ps5_aio_studio_fan_percent", "Fan duty in percent."),
        ("cpu", "ps5_aio_studio_cpu_percent", "Average CPU load in percent."),
        ("power", "ps5_aio_studio_power_watts", "Console power in watts."),
        ("fps", "ps5_aio_studio_fps", "Reported game frames per second."),
    )
    if not rows:
        lines.append("# no samples yet")
    for key, metric, help_text in specs:
        lines.append("# HELP %s %s" % (metric, help_text))
        lines.append("# TYPE %s gauge" % metric)
        value = latest.get(key) if latest else None
        if value is not None:
            lines.append("%s %s" % (metric, _fmt(value)))
    lines.append("# HELP ps5_aio_studio_samples_total Samples in the time window.")
    lines.append("# TYPE ps5_aio_studio_samples_total gauge")
    lines.append("ps5_aio_studio_samples_total %d" % len(rows))
    return "\n".join(lines) + "\n"
