"""Live console monitor from ps5-exporter (Marice/ps5-exporter) and fan control.

ps5-exporter serves Prometheus text metrics on port 9100: temperatures, fan
duty, CPU load and clock, power, memory, filesystems and the running game.
ps5-fan-control (owendswang/ps5-fan-control) reads /data/fan_control.ini and
keeps the fan temperature target applied through /dev/icc_fan.
"""

import re
import urllib.error
import urllib.request

from . import __version__, ftpclient

EXPORTER_PORT = 9100
FAN_INI = "/data/fan_control.ini"
METRICS_LIMIT = 2 * 1024 * 1024

SAMPLE_RE = re.compile(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{(.*)\})?\s+(\S+)(?:\s+\S+)?$")
LABEL_RE = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="((?:[^"\\]|\\.)*)"')

PRESETS = (
    {"id": "quiet", "name": "Quiet", "temperature": 75, "note": "Warmer console, quieter fan."},
    {"id": "balanced", "name": "Balanced", "temperature": 70, "note": "Default fan-control target."},
    {"id": "cool", "name": "Cool", "temperature": 65, "note": "Lower temperature, more fan noise."},
    {"id": "max", "name": "Max cooling", "temperature": 60, "note": "Lowest target, loudest fan."},
)


class MonitorError(Exception):
    pass


def parse_metrics(text):
    samples = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = SAMPLE_RE.match(line)
        if not match:
            continue
        labels = dict(LABEL_RE.findall(match.group(2) or ""))
        try:
            value = float(match.group(3))
        except ValueError:
            continue
        if value != value:  # NaN
            continue
        samples.append((match.group(1), labels, value))
    return samples


def summarize(samples):
    temps = {}
    fs = {}
    cpu_usage = []
    out = {
        "temps": [], "hottest": None, "fanPercent": None, "cpuAvgPercent": None,
        "cpuGHz": None, "powerWatts": None, "fps": None, "uptimeSeconds": None,
        "gameTitleId": "", "gameRunning": False, "info": {}, "memory": {},
        "filesystems": [], "shadowmountGames": None, "exporterVersion": "",
    }
    fan_ratio = None
    for name, labels, value in samples:
        if name == "ps5_temperature_celsius":
            sensor = labels.get("sensor") or "sensor"
            temps[sensor] = value
        elif name == "ps5_fan_duty_ratio":
            fan_ratio = value
        elif name == "ps5_fan_duty_percent":
            out["fanPercent"] = round(value, 1)
        elif name in ("ps5_cpu_usage_ratio", "ps5_cpu_usage_percent"):
            cpu_usage.append(value * 100.0 if "ratio" in name else value)
        elif name == "ps5_cpu_frequency_hertz":
            out["cpuGHz"] = round(value / 1e9, 2)
        elif name == "ps5_power_watts":
            out["powerWatts"] = round(value, 1)
        elif name == "ps5_fps":
            out["fps"] = round(value, 1)
        elif name == "ps5_uptime_seconds":
            out["uptimeSeconds"] = int(value)
        elif name == "ps5_game_running":
            out["gameRunning"] = bool(value)
            if value and labels.get("title_id"):
                out["gameTitleId"] = labels["title_id"]
        elif name == "ps5_game_info":
            if not out["gameTitleId"]:
                out["gameTitleId"] = labels.get("title_id") or ""
        elif name == "ps5_info":
            out["info"] = {
                "model": labels.get("model") or "",
                "firmware": labels.get("firmware") or "",
                "systemVersion": labels.get("system_version") or "",
            }
        elif name == "ps5_exporter_build_info":
            out["exporterVersion"] = labels.get("version") or ""
        elif name == "ps5_swap_size_bytes":
            out["memory"]["swapTotal"] = int(value)
        elif name == "ps5_swap_free_bytes":
            out["memory"]["swapFree"] = int(value)
        elif name == "ps5_memory_wired_bytes":
            out["memory"]["wiredBytes"] = out["memory"].get("wiredBytes", 0) + int(value)
        elif name == "ps5_direct_memory_bytes":
            out["memory"]["directTotal"] = int(value)
        elif name == "ps5_direct_memory_largest_free_bytes":
            out["memory"]["directFree"] = int(value)
        elif name in ("ps5_filesystem_size_bytes", "ps5_filesystem_free_bytes", "ps5_filesystem_avail_bytes"):
            mount = labels.get("mountpoint") or labels.get("mount") or ""
            if not mount:
                continue
            item = fs.setdefault(mount, {"mount": mount, "fstype": labels.get("fstype") or ""})
            if name.endswith("size_bytes"):
                item["size"] = int(value)
            elif name.endswith("free_bytes"):
                item["free"] = int(value)
            else:
                item["avail"] = int(value)
        elif name == "ps5_shadowmount_games":
            out["shadowmountGames"] = int(value)
    if out["fanPercent"] is None and fan_ratio is not None:
        out["fanPercent"] = round(fan_ratio * 100.0 if fan_ratio <= 1.0 else fan_ratio, 1)
    if cpu_usage:
        out["cpuAvgPercent"] = round(sum(cpu_usage) / len(cpu_usage), 1)
    ordered = []
    if "cpu" in temps:
        ordered.append({"sensor": "cpu", "celsius": round(temps["cpu"], 1)})
    soc_keys = sorted(
        (key for key in temps if key != "cpu"),
        key=lambda key: (int(re.sub(r"\D", "", key) or 0), key),
    )
    for key in soc_keys:
        ordered.append({"sensor": key, "celsius": round(temps[key], 1)})
    out["temps"] = ordered
    if ordered:
        hot = max(ordered, key=lambda item: item["celsius"])
        out["hottest"] = {"sensor": hot["sensor"], "celsius": hot["celsius"]}
    filesystems = []
    for mount in sorted(fs):
        item = fs[mount]
        size = int(item.get("size") or 0)
        free = int(item.get("free") if item.get("free") is not None else item.get("avail") or 0)
        if size <= 0:
            continue
        filesystems.append({
            "mount": mount, "fstype": item.get("fstype") or "",
            "size": size, "free": free, "used": max(0, size - free),
        })
    out["filesystems"] = filesystems
    return out


def read(cfg):
    """Fetch and summarize the exporter metrics. Never raises for an offline console."""
    host = str((cfg or {}).get("host") or "").strip()
    if not host:
        return {"online": False, "error": "No PS5 address is set. Open Settings and enter the IP address of your console."}
    url = "http://%s:%d/metrics" % (host, EXPORTER_PORT)
    req = urllib.request.Request(url, headers={"User-Agent": "ProsperoStudio/" + __version__})
    try:
        with urllib.request.urlopen(req, timeout=2.5) as res:
            raw = res.read(METRICS_LIMIT)
            text = raw.decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return {"online": False, "error": "ps5-exporter answered with error %s." % exc.code, "url": url}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {
            "online": False, "url": url,
            "error": "Cannot reach ps5-exporter at %s:%d. Start the payload on the PS5 with Start ps5-exporter on PS5. [%s]"
            % (host, EXPORTER_PORT, exc),
        }
    samples = parse_metrics(text)
    if not samples:
        return {"online": False, "url": url, "error": "ps5-exporter answered, but no metrics were in the page."}
    data = summarize(samples)
    data.update({"online": True, "url": url, "error": ""})
    return data


# -- fan control config ------------------------------------------------------

FAN_DEFAULTS = {
    "target_temperature": 70,
    "enable": 1,
    "xmb_target_temperature": 0,
    "interval": 7,
    "show_status": 0,
    "use_fahrenheit": 0,
}


def parse_fan_ini(text):
    values = dict(FAN_DEFAULTS)
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line[0] in "#;":
            continue
        if "=" not in line:
            continue
        key, _sep, value = line.partition("=")
        key = key.strip().lower()
        value = value.strip()
        if key not in FAN_DEFAULTS:
            continue
        try:
            values[key] = int(value, 10)
        except ValueError:
            continue
    for key in ("target_temperature", "xmb_target_temperature"):
        if not 30 <= values[key] <= 90 and values[key] != 0:
            values[key] = FAN_DEFAULTS[key]
    values["enable"] = 1 if values["enable"] else 0
    values["show_status"] = 1 if values["show_status"] else 0
    values["use_fahrenheit"] = 1 if values["use_fahrenheit"] else 0
    values["interval"] = max(1, min(3600, values["interval"] or FAN_DEFAULTS["interval"]))
    return values


def dump_fan_ini(values):
    lines = [
        "# Fan control config for ps5-fan-control / ShadowMountPlus.",
        "# Written by Prospero Studio. target_temperature is in Celsius (30 to 90).",
        "target_temperature=%d" % int(values["target_temperature"]),
        "enable=%d" % (1 if values.get("enable") else 0),
        "use_fahrenheit=0",
        "show_status=%d" % (1 if values.get("show_status") else 0),
        "interval=%d" % int(values.get("interval") or 7),
        "xmb_target_temperature=%d" % int(values.get("xmb_target_temperature") or 0),
    ]
    return "\n".join(lines) + "\n"


def read_fan(cfg):
    with ftpclient.PS5FTP(cfg, timeout=3) as client:
        text = client.read_text(FAN_INI, missing_ok=True, limit=8 * 1024)
    if text is None:
        return {"ok": True, "exists": False, "path": FAN_INI, "config": dict(FAN_DEFAULTS)}
    return {"ok": True, "exists": True, "path": FAN_INI, "config": parse_fan_ini(text)}


def same_fan_check(cfg, temperature=None, enable=None):
    """Check the fan config on the PS5 now against the values set in the app.

    Returns the read_fan() result. Raises MonitorError when the PS5 has no
    fan config or when the values are not the same, so the payload is not sent.
    """
    fan = read_fan(cfg)
    if not fan.get("exists"):
        raise MonitorError(
            "No %s on the PS5 now. Save a fan target first. The fan payload was not sent." % FAN_INI
        )
    current = fan["config"]
    if temperature is not None:
        try:
            wanted = int(temperature)
        except (TypeError, ValueError):
            raise MonitorError("The fan target temperature must be a number from 30 to 90.")
        if wanted != int(current["target_temperature"]):
            raise MonitorError(
                "The fan target set here (%d C) is not the same as on the PS5 now (%d C). "
                "Save the target first. The fan payload was not sent."
                % (wanted, current["target_temperature"])
            )
    if enable is not None and bool(enable) != bool(current["enable"]):
        raise MonitorError(
            "Fan control is set %s here, but it is %s on the PS5 now. "
            "Save the target or press Refresh first. The fan payload was not sent."
            % ("on" if enable else "off", "on" if current["enable"] else "off")
        )
    return fan


def save_fan(cfg, temperature=None, enable=True, preset=None):
    if preset:
        match = next((item for item in PRESETS if item["id"] == str(preset)), None)
        if match is None:
            raise MonitorError("Unknown fan preset.")
        temperature = match["temperature"]
        enable = True
    with ftpclient.PS5FTP(cfg, timeout=5) as client:
        text = client.read_text(FAN_INI, missing_ok=True, limit=8 * 1024)
        current = parse_fan_ini(text) if text is not None else dict(FAN_DEFAULTS)
        if temperature is not None:
            try:
                temperature = int(temperature)
            except (TypeError, ValueError):
                raise MonitorError("The fan target temperature must be a number from 30 to 90.")
            if not 30 <= temperature <= 90:
                raise MonitorError("The fan target temperature must be from 30 to 90 degrees C.")
            current["target_temperature"] = temperature
        current["enable"] = 1 if enable else 0
        client.write_text(FAN_INI, dump_fan_ini(current))
    if enable:
        message = "Fan target set to %d C in %s. The fan payload applies it within a few seconds." % (
            current["target_temperature"], FAN_INI
        )
    else:
        message = "Fan control is off in %s (enable=0). The PS5 uses its own fan target." % FAN_INI
    return {"ok": True, "path": FAN_INI, "config": current, "message": message}
