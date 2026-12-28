"""Detect the PS5 firmware version and name the jailbreak that fits it.

Two sources, in this order:
  1. the shsrv banner on port 2323 (the S/W line)
  2. ps5-exporter /metrics on port 9100 (ps5_info firmware label)

The version is shown as "13.40" (major.minor). The jailbreak map follows the
public projects checked on 2026-12-28:

  1.00 to 5.50       UMTX browser chain, WebKit Autoloader (pinky fork)
  6.00 to 6.50       Y2JB through the YouTube app
  7.00 to 13.60      Relapse, WebKit Autoloader (7.00-10.01, 10.20-11.60, 12.00-13.60)
  14.00 to 14.42     ElNino (14.00, 14.10, 14.20, 14.22, 14.23, 14.40, 14.42)
                     + Kraken/AniketosHEN option on 14.00 and 14.10
  all 14.xx         kstuff layer: ElKerninoStuff 0.1.6; HEN: nexHEN v1.50+
  other versions     no public jailbreak in this app
"""

import re

from . import monitor, shell

WEBKIT_PINKY = ((1, 0), (5, 50))
Y2JB = ((6, 0), (6, 50))
WEBKIT_RELAPSE = ((7, 0), (13, 60))
KRAKEN_PAIRS = ((14, 0), (14, 10))
ELNINO_FIRMWARES = ("14.00", "14.10", "14.20", "14.22", "14.23", "14.40", "14.42")
ELNINO_PAIRS = tuple(sorted((int(item.split(".")[0]), int(item.split(".")[1])) for item in ELNINO_FIRMWARES))

# Public links for the tools named in the map (checked 2026-12-27).
URL_UMTX = "https://github.com/PS5Dev/PS5-UMTX-Jailbreak"
URL_WEBKIT = "https://github.com/itsPLK/ps5-webkit-autoloader"
URL_RELAPSE = "https://github.com/ntfargo/Relapse-Exploit"
URL_Y2JB = "https://github.com/Gezine/Y2JB"
URL_ELNINO = "https://github.com/BreadJS/elnino"
URL_KRAKEN = "https://github.com/MotoSquid/PS5-Kraken-Jailbreak"
URL_ANIKETOS = "https://github.com/xS3Cx/AniketosHEN"
URL_KSTUFF = "https://github.com/EchoStretch/kstuff-ng"
URL_KSTUFF_14 = "https://github.com/Fenix46/kstuff-ng-14.xx"
URL_NEXHEN = "https://github.com/ItsJokerZz/nexHEN/releases/tag/v1.50"
URL_ETAHEN = "https://github.com/etaHEN/etaHEN"

# "13.400.001", "13.40", "013.040.000" or "11.600.005" (Prospero system software string).
VERSION_RE = re.compile(r"(\d{1,3})\.(\d{2,3})(?:\.(\d{1,3}))?")
SW_RE = re.compile(r"S/W:\s*(\S+)")
MODEL_RE = re.compile(r"Model:\s*(.+)")
SERIAL_RE = re.compile(r"S/N:\s*(\S+)")


class FirmwareError(Exception):
    pass


def parse_version(text):
    """Turn a PS5 version string into {version, full, major, minor, patch}.

    '13.400.001' -> 13.40 (13.40.001). '13.40' -> 13.40 (13.40.000).
    Returns None when the text has no version.
    """
    match = VERSION_RE.search(str(text or ""))
    if not match:
        return None
    major = int(match.group(1))
    raw_minor = match.group(2)
    if len(raw_minor) == 3 and raw_minor.endswith("0"):
        # Prospero strings pad the minor: "13.400.001" and "013.040.000" are both 13.40.
        minor = int(raw_minor) if raw_minor.startswith("0") else int(raw_minor) // 10
    else:
        minor = int(raw_minor)
    patch = int(match.group(3) or 0)
    if major < 1 or major > 99 or minor > 99 or patch > 999:
        return None
    return {
        "version": "%d.%02d" % (major, minor),
        "full": "%d.%02d.%03d" % (major, minor, patch),
        "major": major,
        "minor": minor,
        "patch": patch,
    }


def parse_banner(text):
    """Read the model, serial number and S/W version from the shsrv banner."""
    raw = str(text or "")
    sw = SW_RE.search(raw)
    model = MODEL_RE.search(raw)
    serial = SERIAL_RE.search(raw)
    return {
        "raw": raw[:1500],
        "software": sw.group(1) if sw else "",
        "model": model.group(1).strip() if model else "",
        "serial": serial.group(1) if serial else "",
    }


def _pair(parsed):
    return (parsed["major"], parsed["minor"])


def _tool(name, version, url, note=""):
    return {"name": name, "version": version, "url": url, "note": note}


def _elnino_jailbreak(parsed):
    pair = _pair(parsed)
    label = parsed["version"]
    kraken = pair in KRAKEN_PAIRS
    tools = [
        _tool("ElNino", "14.00 to 14.42", URL_ELNINO, "WebKit chain from the browser; can take a few tries."),
        _tool("ElKerninoStuff", "0.1.6", URL_KSTUFF_14, "kstuff for 14.00 to 14.42; lets your own game backups start."),
        _tool("nexHEN", "v1.50+", URL_NEXHEN, "PS5 HEN with full 14.00 to 14.42 support."),
    ]
    options = []
    if kraken:
        tools += [
            _tool("Kraken (Inkjet)", "1.1.0-alpha / Legacy Galberik 1.0", URL_KRAKEN,
                  "Second web chain for 14.00 and 14.10; runs kstuff and AniketosHEN from the same page."),
            _tool("AniketosHEN", "0.04w / 2.1", URL_ANIKETOS, "HEN for 14.00 and 14.10."),
        ]
        options.append({
            "name": "Kraken (Inkjet) + AniketosHEN",
            "note": ("Second public chain for 14.00 and 14.10. The 14.10 packages are newer and less tested "
                     "than 14.00. Use one chain at a time."),
            "url": URL_KRAKEN,
        })
    note = (
        "Firmware %s fits ElNino (all 14.xx releases; 14.40 and 14.42 were added on 24 December 2026). "
        "Use the ElNino card below or the public DNS 45.56.67.85. After the chain starts elfldr, load "
        "ElKerninoStuff kstuff (not the older kstuff), then nexHEN v1.50 or newer, then press Save autoload "
        "package below. The chain can take a few tries." % label
    )
    if kraken:
        note += " Kraken (Inkjet) also works on %s, with AniketosHEN." % label
    return {
        "id": "elnino", "name": "ElNino + nexHEN v1.50+", "page": "jailbreak", "note": note,
        "chain": "ElNino (browser)", "kstuff": "ElKerninoStuff 0.1.6",
        "hen": "nexHEN v1.50+ (or AniketosHEN with Kraken)" if kraken else "nexHEN v1.50+",
        "tools": tools, "options": options,
    }


def jailbreak_for(version):
    """Pick the right public jailbreak for a firmware version. Pure function."""
    parsed = parse_version(version) if isinstance(version, str) else version
    if not parsed:
        return {
            "id": "unknown", "name": "Unknown firmware", "page": "jailbreak", "note":
                "The firmware version was not read, so no jailbreak can be picked. Check the Guides page.",
            "chain": "", "kstuff": "", "hen": "", "tools": [], "options": [],
        }
    pair = _pair(parsed)
    label = parsed["version"]
    if pair in ELNINO_PAIRS:
        return _elnino_jailbreak(parsed)
    if WEBKIT_RELAPSE[0] <= pair <= WEBKIT_RELAPSE[1]:
        if pair <= (10, 1):
            relapse_span = "7.00 to 10.01"
        elif pair <= (11, 60):
            relapse_span = "10.20 to 11.60"
        else:
            relapse_span = "12.00 to 13.60"
        return {
            "id": "webkit", "name": "WebKit Autoloader (Relapse)", "page": "jailbreak",
            "note": (
                "Firmware %s fits the WebKit Autoloader (card at the top of this page). The autoloader uses "
                "the Relapse chain; this version is in the %s range." % (label, relapse_span)
            ),
            "chain": "Relapse + WebKit Autoloader",
            "kstuff": "kstuff-ng v1.06 (1.00 to 14.42)",
            "hen": "etaHEN or nexHEN (run one HEN at a time)",
            "tools": [
                _tool("WebKit Autoloader", "v0.9.x", URL_WEBKIT, "Home screen app: exploit, Relapse, elfldr, autoload."),
                _tool("Relapse", "exploit", URL_RELAPSE, "Browser chain for %s." % relapse_span),
                _tool("kstuff-ng", "v1.06", URL_KSTUFF, "kstuff for 1.00 to 14.42; use kstuff-14xx.elf on 14.xx."),
                _tool("nexHEN", "v1.10+ (v1.50 adds 14.xx)", URL_NEXHEN, "HEN with FTP, ELF loader, cheats and plugins."),
                _tool("etaHEN", "1.00 to 10.01", URL_ETAHEN, "Other HEN for older firmware."),
            ],
            "options": [],
        }
    if Y2JB[0] <= pair <= Y2JB[1]:
        return {
            "id": "y2jb", "name": "Y2JB (YouTube app)", "page": "jailbreak",
            "note": (
                "Firmware %s has no Relapse chain. Use Y2JB through the YouTube app. After elfldr starts, "
                "load kstuff-ng (1.00 to 14.42) and a HEN (etaHEN or nexHEN)." % label
            ),
            "chain": "Y2JB (YouTube app)",
            "kstuff": "kstuff-ng v1.06 (1.00 to 14.42)",
            "hen": "etaHEN or nexHEN",
            "tools": [
                _tool("Y2JB", "YouTube entry (6.00 to 10.01)", URL_Y2JB, "Starts the exploit from the YouTube app."),
                _tool("kstuff-ng", "v1.06", URL_KSTUFF, "kstuff for 1.00 to 14.42; use kstuff-14xx.elf on 14.xx."),
                _tool("etaHEN", "1.00 to 10.01", URL_ETAHEN, "HEN for older firmware."),
                _tool("nexHEN", "v1.10+", URL_NEXHEN, "HEN with FTP, ELF loader, cheats and plugins."),
            ],
            "options": [],
        }
    if WEBKIT_PINKY[0] <= pair <= WEBKIT_PINKY[1]:
        return {
            "id": "webkit-pinky", "name": "WebKit Autoloader (pinky fork)", "page": "jailbreak",
            "note": (
                "Firmware %s fits the pinky fork of the WebKit Autoloader on the UMTX browser chain. It is "
                "listed in Other ways to jailbreak on this page and in the Guides page." % label
            ),
            "chain": "UMTX browser chain",
            "kstuff": "kstuff-ng v1.06 (1.00 to 14.42)",
            "hen": "etaHEN (older builds) or nexHEN",
            "tools": [
                _tool("UMTX Jailbreak", "up to 5.50", URL_UMTX, "Browser chain for early firmware."),
                _tool("WebKit Autoloader (pinky fork)", "v0.4", URL_WEBKIT, "Fork for 1.00 to 5.50."),
                _tool("kstuff-ng", "v1.06", URL_KSTUFF, "kstuff for 1.00 to 14.42; use kstuff-14xx.elf on 14.xx."),
            ],
            "options": [],
        }
    if pair > ELNINO_PAIRS[-1]:
        return {
            "id": "none", "name": "No public jailbreak yet", "page": "guides",
            "note": (
                "Firmware %s is newer than the chains in this app support (up to %s). Do not update if you "
                "want a jailbreak. Check the Guides page for new chains." % (label, ELNINO_FIRMWARES[-1])
            ),
            "chain": "", "kstuff": "", "hen": "", "tools": [], "options": [],
        }
    if pair[0] == 14:
        return {
            "id": "none", "name": "No ElNino support for this version", "page": "guides",
            "note": (
                "ElNino covers 14.00, 14.10, 14.20, 14.22, 14.23, 14.40 and 14.42, but not %s. Keep the "
                "console on this firmware and check the Guides page for news." % label
            ),
            "chain": "", "kstuff": "", "hen": "", "tools": [], "options": [],
        }
    if pair[0] == 6:
        return {
            "id": "none", "name": "No public jailbreak for this version", "page": "guides",
            "note": (
                "Y2JB covers 6.00 to 6.50, and Relapse starts at 7.00. This app has no public chain for "
                "firmware %s. Check the Guides page for other entry points." % label
            ),
            "chain": "", "kstuff": "", "hen": "", "tools": [], "options": [],
        }
    if pair < WEBKIT_PINKY[0]:
        return {
            "id": "old", "name": "Firmware older than the WebKit Autoloader", "page": "guides",
            "note": (
                "Firmware %s is older than 1.00. Check Other ways to jailbreak on this page and the Guides page."
                % label
            ),
            "chain": "", "kstuff": "", "hen": "", "tools": [], "options": [],
        }
    return {
        "id": "none", "name": "No known public jailbreak", "page": "guides",
        "note": (
            "This app has no public jailbreak for firmware %s (the pinky fork ends at 5.50, Y2JB covers "
            "6.00 to 6.50, and Relapse starts at 7.00). Check the Guides page for other entry points." % label
        ),
        "chain": "", "kstuff": "", "hen": "", "tools": [], "options": [],
    }


def _result(parsed, source, model="", serial="", notes=None, raw=""):
    return {
        "ok": True,
        "version": parsed["version"],
        "full": parsed["full"],
        "source": source,
        "model": model,
        "serial": serial,
        "jailbreak": jailbreak_for(parsed),
        "notes": notes or [],
        "raw": raw,
    }


def detect(cfg):
    """Read the firmware version from shsrv, then ps5-exporter. Raises FirmwareError."""
    notes = []
    model = ""
    serial = ""
    banner_text = ""
    shell_error = ""
    try:
        banner_text = shell.banner(cfg)
    except shell.ShellError as exc:
        shell_error = str(exc)
    shell_parsed = None
    if banner_text:
        info = parse_banner(banner_text)
        model, serial = info["model"], info["serial"]
        if info["software"]:
            shell_parsed = parse_version(info["software"])
            if shell_parsed is None:
                notes.append("shsrv reported S/W %s, but it is not a firmware version." % info["software"][:40])
        else:
            notes.append("The shsrv banner had no S/W line.")
    exporter = None
    try:
        exporter = monitor.read(cfg)
    except Exception:
        exporter = None
    exp_info = (exporter or {}).get("info") or {}
    exp_parsed = None
    exp_raw = ""
    for key in ("firmware", "systemVersion"):
        candidate = parse_version(exp_info.get(key) or "")
        if candidate:
            exp_parsed, exp_raw = candidate, str(exp_info.get(key) or "")
            break
    if not model:
        model = str(exp_info.get("model") or "")
    if shell_parsed:
        if exp_parsed and exp_parsed["version"] != shell_parsed["version"]:
            notes.append(
                "shsrv reported %s and ps5-exporter reported %s. The shsrv version is used."
                % (shell_parsed["version"], exp_parsed["version"])
            )
        return _result(shell_parsed, "shsrv", model, serial, notes, banner_text)
    if exp_parsed:
        notes.append("shsrv was not reachable, so the version comes from ps5-exporter.")
        return _result(exp_parsed, "ps5-exporter", model, serial, notes, exp_raw)
    message = "Could not read the firmware version. Start shsrv (Shell server) or ps5-exporter on the PS5, then try again."
    if shell_error:
        message += " [shsrv: %s]" % shell_error[:120]
    raise FirmwareError(message)
