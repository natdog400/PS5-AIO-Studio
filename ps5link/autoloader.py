"""WebKit Autoloader (itsPLK/ps5-webkit-autoloader) helpers.

Two ways to set it up:
  - PS5 already jailbroken: send the installer ELF to elfldr (port 9021).
  - PS5 not jailbroken: run the host tool on the PC, set the PS5 DNS to the
    PC address, then open Settings -> User's Guide on the console.

After setup, the autoloader runs the exploit, starts elfldr and loads the
payloads in /data/ps5_autoloader/autoload.txt. When there is no autoload.txt,
it starts Payload Manager instead.
"""

import hashlib
import json
import os
import posixpath
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

from . import discover, ftpclient, payloads, settings

REPO = "itsPLK/ps5-webkit-autoloader"
API_URL = "https://api.github.com/repos/%s/releases/latest" % REPO
RELEASES_URL = "https://github.com/%s/releases" % REPO
USER_AGENT = "PS5AIOStudio/0.4"

AUTOLOAD_DIR = "/data/ps5_autoloader"
AUTOLOAD_TXT = AUTOLOAD_DIR + "/autoload.txt"
PAYLOAD_DIR = "/data/nexHEN/payloads"
USB_DIR_NAME = "ps5_autoloader"
USB_MOUNT_RE = re.compile(r"^/mnt/usb[0-7]$")
EXTENSIONS = (".elf", ".bin", ".self")
MAX_WAIT_MS = 600000
HOST_LOG = os.path.join(settings.AUTOLOADER_DIR, "host.log")
HOST_PID = os.path.join(settings.AUTOLOADER_DIR, "host.pid")

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_HOST_RE = re.compile(r"^webkit-autoloader-host_.*\.(py|exe)$", re.IGNORECASE)


class AutoloaderError(Exception):
    pass


_latest_lock = threading.Lock()
_latest_cache = {"time": 0.0, "data": None}
_host_lock = threading.RLock()
_host = {"proc": None}
_oneclick_lock = threading.RLock()
_oneclick = {"offset": None, "active": False, "called": False}
ONECLICK_TAIL = 6000
# PC ports the WebKit Autoloader host tool listens on (DNS and HTTPS).
ONECLICK_PC_PORTS = (53, 443)
# Check the PS5 ELF loader at most this often after the console called in.
ONECLICK_FINISH_EVERY = 5.0
_finish_lock = threading.RLock()
_console_cache = {"key": "", "time": 0.0, "ready": False}
# Lines the host tool prints when the PS5 reaches it (see its Status class).
ONECLICK_CALL_IN = (
    "ps5 is talking to us", "https request received", "user's guide document served",
    "[tls ] handshake ok", "[http] ",
)


# -- release lookup and download --------------------------------------------

def _digest_hex(asset):
    digest = str(asset.get("digest") or "")
    if digest.lower().startswith("sha256:"):
        return digest[7:].strip().lower()
    return ""


def _asset_info(asset):
    return {
        "name": str(asset.get("name") or ""),
        "size": int(asset.get("size") or 0),
        "url": str(asset.get("browser_download_url") or ""),
        "sha256": _digest_hex(asset),
    }


def latest(refresh=False):
    """Return the newest WebKit Autoloader release with its release files."""
    with _latest_lock:
        cached = _latest_cache["data"]
        if not refresh and cached and time.time() - _latest_cache["time"] < 600:
            return dict(cached)
    req = urllib.request.Request(
        API_URL,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            data = json.load(res)
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            raise AutoloaderError("GitHub is limiting requests right now. Wait a few minutes and try again.") from exc
        raise AutoloaderError("GitHub returned error %s." % exc.code) from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise AutoloaderError("Cannot reach GitHub. Check your internet connection. [%s]" % exc) from exc
    if not isinstance(data, dict):
        raise AutoloaderError("GitHub sent an unexpected answer.")
    installer = host_py = host_exe = None
    for asset in data.get("assets") or []:
        name = str(asset.get("name") or "").lower()
        if name.startswith("webkit-autoloader-installer_") and name.endswith(".elf"):
            installer = asset
        elif name.startswith("webkit-autoloader-host_") and name.endswith(".py"):
            host_py = asset
        elif name.startswith("webkit-autoloader-host_") and name.endswith(".exe"):
            host_exe = asset
    if not installer or not installer.get("browser_download_url"):
        raise AutoloaderError("The latest release has no installer ELF file.")
    if not host_py or not host_py.get("browser_download_url"):
        raise AutoloaderError("The latest release has no host tool (.py).")
    info = {
        "tag": str(data.get("tag_name") or ""),
        "page": str(data.get("html_url") or RELEASES_URL),
        "published": str(data.get("published_at") or ""),
        "installer": _asset_info(installer),
        "host_py": _asset_info(host_py),
        "host_exe": _asset_info(host_exe) if host_exe and host_exe.get("browser_download_url") else None,
    }
    with _latest_lock:
        _latest_cache["time"] = time.time()
        _latest_cache["data"] = info
    return dict(info)


def _download(asset, dest):
    """Download one release file and check the SHA-256 published on GitHub."""
    if not asset or not asset.get("url"):
        raise AutoloaderError("That release file is not available.")
    tmp = dest + ".part"
    digest = hashlib.sha256()
    try:
        req = urllib.request.Request(asset["url"], headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=120) as res, open(tmp, "wb") as out:
                while True:
                    chunk = res.read(256 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    digest.update(chunk)
        except urllib.error.HTTPError as exc:
            raise AutoloaderError("Download failed with error %s." % exc.code) from exc
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise AutoloaderError("Download failed. Check your internet connection. [%s]" % exc) from exc
        if not os.path.exists(tmp) or os.path.getsize(tmp) == 0:
            raise AutoloaderError("Download failed: the file is empty.")
        actual = digest.hexdigest()
        expected = str(asset.get("sha256") or "").lower()
        if expected and actual != expected:
            raise AutoloaderError(
                "The downloaded file does not match the SHA-256 from GitHub. It was removed. Try again later."
            )
        os.replace(tmp, dest)
        return {"size": os.path.getsize(dest), "sha256": actual, "verified": bool(expected)}
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def install(cfg, mode="install"):
    """Download the installer ELF. mode 'install' also sends it to the ELF loader."""
    if mode not in ("install", "library"):
        raise AutoloaderError("Unknown install mode.")
    info = latest()
    asset = info["installer"]
    name = posixpath.basename(asset["name"])
    if not name or not name.lower().endswith(".elf") or "/" in name or "\\" in name:
        raise AutoloaderError("The release file name is not valid.")
    settings.ensure_dirs()
    lib_path = os.path.join(settings.LIB_DIR, name)
    got = _download(asset, lib_path)
    if mode == "library":
        message = "WebKit Autoloader %s installer saved to your payload library." % info["tag"]
    else:
        host = str(cfg.get("host") or "").strip()
        if not host:
            raise AutoloaderError(
                "Saved the installer to your payload library, but no PS5 address is set. "
                "Open Settings, then press Install + Run again."
            )
        with open(lib_path, "rb") as f:
            data = f.read()
        payloads.send(cfg, data)
        port = cfg.get("elf_port") or 9021
        message = (
            "WebKit Autoloader %s saved to your payload library and sent to the ELF loader on %s:%s. "
            "Reboot the PS5 once, then launch WebKit Autoloader from the home screen."
            % (info["tag"], host, port)
        )
    return {
        "ok": True, "message": message, "tag": info["tag"], "asset": name,
        "size": got["size"], "sha256": got["sha256"], "verified": got["verified"],
    }


# -- host tool (for a PS5 that is not jailbroken yet) ------------------------

def _find_host_tool():
    try:
        names = [
            name for name in os.listdir(settings.AUTOLOADER_DIR)
            if _HOST_RE.match(name) and os.path.isfile(os.path.join(settings.AUTOLOADER_DIR, name))
        ]
    except OSError:
        return None
    if not names:
        return None

    def rank(name):
        return (0 if name.lower().endswith(".py") else 1, -os.path.getmtime(os.path.join(settings.AUTOLOADER_DIR, name)))

    names.sort(key=rank)
    return os.path.join(settings.AUTOLOADER_DIR, names[0])


def lan_ip():
    """The best guess for this PC's address on the local network."""
    ips = discover.local_ipv4s()

    def rank(ip):
        if ip.startswith("192.168."):
            return 0
        if ip.startswith("10."):
            return 1
        if ip.startswith("172."):
            return 2
        return 3

    return sorted(ips, key=rank)[0] if ips else ""


def _log_tail(limit=6000):
    try:
        with open(HOST_LOG, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - limit))
            raw = f.read()
    except OSError:
        return ""
    return ANSI_RE.sub("", raw.decode("utf-8", "replace")).strip()


def _pid_alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                return False
            try:
                code = ctypes.c_ulong()
                if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return False
                return code.value == 259  # STILL_ACTIVE
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _pid_is_host(pid, tool_name):
    """True only when pid is alive and looks like the WebKit Autoloader host tool."""
    if not _pid_alive(pid):
        return False
    tool = str(tool_name or "").lower()
    if os.name == "nt":
        try:
            out = subprocess.run(
                ["tasklist", "/FI", "PID eq %d" % int(pid), "/FO", "CSV", "/NH"],
                capture_output=True, text=True, timeout=5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).stdout.lower()
        except Exception:
            return False
        if not out.strip():
            return False
        return "python" in out or (bool(tool) and tool in out)
    try:
        with open("/proc/%d/cmdline" % int(pid), "rb") as f:
            cmd = f.read().decode("utf-8", "replace").lower()
    except OSError:
        return False
    return "webkit-autoloader-host" in cmd


def _read_pidfile():
    try:
        with open(HOST_PID, "r", encoding="utf-8") as f:
            data = json.load(f)
        pid = int(data.get("pid") or 0)
        if pid > 0:
            return {"pid": pid, "tool": str(data.get("tool") or "")}
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return None


def _write_pidfile(pid, tool):
    settings.ensure_dirs()
    try:
        with open(HOST_PID, "w", encoding="utf-8") as f:
            json.dump({"pid": int(pid), "tool": tool}, f)
    except OSError:
        pass


def _remove_pidfile():
    try:
        os.remove(HOST_PID)
    except OSError:
        pass


def host_status():
    external = None
    with _host_lock:
        proc = _host["proc"]
        running = proc is not None and proc.poll() is None
        code = None if running else (proc.returncode if proc is not None else None)
        if proc is not None and not running:
            _host["proc"] = None
            _remove_pidfile()
        if not running:
            info = _read_pidfile()
            if info and _pid_is_host(info["pid"], info["tool"]):
                # Started by an earlier run of this app and still alive.
                running = True
                code = None
                external = info
            elif info:
                _remove_pidfile()
    tool = _find_host_tool()
    tool_name = os.path.basename(tool) if tool else (external["tool"] if external else "")
    return {
        "ok": True,
        "running": running,
        "exit": code,
        "tool": tool_name,
        "downloaded": bool(tool),
        "external": bool(external),
        "lan_ip": lan_ip(),
        "log": _log_tail(),
    }


def host_tool(kind):
    """Download the host tool (.py or .exe) and check its SHA-256."""
    if kind not in ("py", "exe"):
        raise AutoloaderError("Pick the .py or .exe host tool.")
    info = latest()
    asset = info["host_py"] if kind == "py" else info.get("host_exe")
    if not asset:
        raise AutoloaderError("This release has no host tool for that platform. Use the .py file.")
    name = posixpath.basename(asset["name"])
    if not name or os.path.splitext(name)[1].lower() != "." + kind or "/" in name or "\\" in name:
        raise AutoloaderError("The release file name is not valid.")
    settings.ensure_dirs()
    dest = os.path.join(settings.AUTOLOADER_DIR, name)
    got = _download(asset, dest)
    return {
        "ok": True, "kind": kind, "name": name, "size": got["size"],
        "sha256": got["sha256"], "verified": got["verified"],
        "message": "%s saved to data/autoloader." % name,
    }


def host_start():
    """Start the downloaded host tool (DNS on 53, HTTPS on 443) in the background."""
    tool = _find_host_tool()
    if not tool:
        raise AutoloaderError("Download the host tool first.")
    with _host_lock:
        proc = _host["proc"]
        if proc is not None and proc.poll() is None:
            return host_status()
        info = _read_pidfile()
        if info and _pid_is_host(info["pid"], info["tool"]):
            return host_status()
        _remove_pidfile()
        settings.ensure_dirs()
        command = [tool] if tool.lower().endswith(".exe") else [sys.executable, "-u", tool]
        ip = lan_ip()
        if ip:
            command += ["--ip", ip]
        command.append("--no-color")
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        kwargs = {
            "cwd": settings.AUTOLOADER_DIR,
            "stdin": subprocess.DEVNULL,
            "stdout": None,
            "stderr": subprocess.STDOUT,
            "env": env,
        }
        try:
            log = open(HOST_LOG, "wb")
        except OSError as exc:
            raise AutoloaderError("Cannot write the host log in data/autoloader. [%s]" % exc) from exc
        try:
            kwargs["stdout"] = log
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            else:
                kwargs["start_new_session"] = True
            _host["proc"] = subprocess.Popen(command, **kwargs)
            _write_pidfile(_host["proc"].pid, os.path.basename(tool))
        except OSError as exc:
            raise AutoloaderError("Cannot start the host tool: %s" % exc) from exc
        finally:
            log.close()
    time.sleep(0.9)  # let it print its first lines or fail
    return host_status()


def host_stop():
    with _host_lock:
        proc = _host["proc"]
        _host["proc"] = None
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
        except OSError:
            pass
        _remove_pidfile()
        return host_status()
    info = _read_pidfile()
    if info and _pid_is_host(info["pid"], info["tool"]):
        try:
            os.kill(info["pid"], signal.SIGTERM)
        except OSError:
            pass
        for _ in range(20):
            if not _pid_alive(info["pid"]):
                break
            time.sleep(0.1)
    _remove_pidfile()
    return host_status()


# -- one-press jailbreak (host tool + watch for the console) -----------------

def _host_log_size():
    try:
        return os.path.getsize(HOST_LOG)
    except OSError:
        return 0


def _log_since(offset, limit=ONECLICK_TAIL):
    """New host log text after byte offset. An offset past the end means the file was rewritten."""
    try:
        with open(HOST_LOG, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            start = offset if 0 <= offset <= size else 0
            f.seek(start)
            raw = f.read()
    except OSError:
        return ""
    return ANSI_RE.sub("", raw.decode("utf-8", "replace")).strip()[-limit:]


def _called_in(text):
    low = str(text or "").lower()
    return any(mark in low for mark in ONECLICK_CALL_IN)


def _oneclick_cfg():
    try:
        return settings.load()
    except Exception:
        return {}


def _host_log_has(mark):
    """True when the current host log (this run) has this line."""
    try:
        with open(HOST_LOG, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 65536))
            text = ANSI_RE.sub("", f.read().decode("utf-8", "replace")).lower()
    except OSError:
        return False
    return str(mark).lower() in text


def _pc_port_open(port):
    """True when the host tool reports that it listens on this PC port.

    The host tool serves DNS on UDP and HTTPS on TCP. Do not probe them with a
    TCP connect: a connect to 443 starts a TLS handshake and writes a FAILED
    line to the host log, and DNS would not answer a TCP connect at all. The
    host prints its listening lines after it binds ("DNS on UDP 53", "HTTPS on
    TCP 443").
    """
    try:
        port = int(port)
    except (TypeError, ValueError):
        return False
    if port == 53:
        return _host_log_has("dns on udp 53")
    return _host_log_has("https on tcp %s" % port)


def _elf_answers(host, port):
    """True when the PS5 ELF loader answers on its TCP port."""
    try:
        with socket.create_connection((str(host), int(port)), timeout=0.8):
            return True
    except (OSError, ValueError):
        return False


def _reset_finish_cache():
    with _finish_lock:
        _console_cache.update({"key": "", "time": 0.0, "ready": False})


def _console_ready(host, port):
    """Cached check of the PS5 ELF loader port, so the 2 s page poll stays fast."""
    key = "%s:%s" % (host, int(port))
    now = time.monotonic()
    with _finish_lock:
        if _console_cache["key"] == key and now - _console_cache["time"] < ONECLICK_FINISH_EVERY:
            return bool(_console_cache["ready"])
    ready = bool(host) and _elf_answers(host, port)
    with _finish_lock:
        _console_cache.update({"key": key, "time": now, "ready": ready})
    return ready


def _preflight(host, cfg):
    """Checks that show whether this PC is ready for the manual PS5 test."""
    downloaded = bool(host.get("downloaded"))
    running = bool(host.get("running"))
    tool = str(host.get("tool") or "")
    ps5 = str((cfg or {}).get("host") or "").strip()
    items = [
        {
            "key": "tool", "label": "Host tool file is in data/autoloader", "ok": downloaded,
            "detail": ("Found %s." % tool) if downloaded else "Download the host tool first.",
        },
        {
            "key": "running", "label": "Host tool is running on this PC", "ok": running,
            "detail": "Running." if running else "Press Start and wait for my PS5.",
        },
    ]
    for port in ONECLICK_PC_PORTS:
        # Only trust the host log while the host runs: the log of an old run stays on disk.
        opened = bool(running and _pc_port_open(port))
        label = "Port %s (%s) is listening on this PC" % (port, "DNS" if port == 53 else "HTTPS")
        if opened:
            detail = "The host tool says it listens on port %s." % port
        elif running:
            detail = "The host tool does not report port %s yet. Read the host log: another program may use it, or Windows blocked it." % port
        else:
            detail = "Start the host tool to open port %s." % port
        items.append({"key": "port%s" % port, "label": label, "ok": opened, "detail": detail})
    items.append({
        "key": "ps5", "label": "PS5 address is set in Settings", "ok": bool(ps5),
        "detail": "The saved PS5 address is ready." if ps5 else "Open Settings and enter the PS5 address.",
    })
    return items


def oneclick_start():
    """Start the host tool and watch its log for the first request from the PS5."""
    with _oneclick_lock:
        # Clear any earlier watch first, also when host_start() raises.
        _oneclick.update({"offset": None, "active": False, "called": False})
        _reset_finish_cache()
        host = host_start()
        if host.get("running"):
            # Old lines (and the startup banner) are before this offset.
            _oneclick.update({"offset": _host_log_size(), "active": True})
    return oneclick_status()


def oneclick_status():
    """State of the one-press jailbreak flow for the Jailbreak page."""
    host = host_status()
    running = bool(host.get("running"))
    ip = str(host.get("lan_ip") or lan_ip() or "")
    with _oneclick_lock:
        offset = _oneclick["offset"]
        active = bool(_oneclick["active"])
        if active and not running:
            _oneclick.update({"offset": None, "active": False, "called": False})
            _reset_finish_cache()
            offset, active = None, False
        log = _log_since(offset) if offset is not None else ""
        if active and running and not _oneclick["called"] and _called_in(log):
            # Keep it: a long host log pushes the first call-in lines out of the tail.
            _oneclick["called"] = True
        called = bool(active and running and _oneclick["called"])
    cfg = _oneclick_cfg()
    preflight = _preflight(host, cfg)
    ready = all(item["ok"] for item in preflight)
    try:
        console_port = int(cfg.get("elf_port") or 9021)
    except (TypeError, ValueError):
        console_port = 9021
    console_ready = False
    finish_message = ""
    if called:
        console_ready = _console_ready(str(cfg.get("host") or "").strip(), console_port)
        if console_ready:
            finish_message = "Jailbreak finished: the PS5 answers on the ELF loader."
        else:
            finish_message = "Jailbreak chain is still running on the TV."
    if ip:
        dns_note = "Set the PS5 DNS to %s and open Settings > User's Guide on the PS5." % ip
    else:
        dns_note = "No LAN address was found for this PC. Connect this PC to the same network as the PS5, then try again."
    if called:
        message = "Your PS5 called in. The jailbreak chain is starting on the TV."
    elif active and running:
        message = "Waiting for your PS5. Set the PS5 DNS to the PC address shown above, then open Settings > User's Guide on the PS5."
    elif running:
        message = "The host tool is running. Press Start and wait for my PS5 to watch for the console."
    elif host.get("exit") is not None:
        message = (
            "The host tool stopped (exit code %s). Read the host log below. "
            "A common cause is another program using port 53, 443 or 80." % host.get("exit")
        )
    elif not host.get("downloaded"):
        message = "No host tool is downloaded yet. Press Host tool (.py) first, then press Start again."
    else:
        message = "The host tool is not running. Press Start and wait for my PS5."
    steps = [
        {"done": running, "text": "Host tool runs on this PC (ports 53, 443 and 80)."},
        {"done": called, "text": "PS5 DNS is set to this PC."},
        {"done": called, "text": "User's Guide is open on the PS5 and the console has called in."},
    ]
    return {
        "ok": True, "running": running, "waiting": active, "called_in": called,
        "lan_ip": ip, "dns_note": dns_note, "log": log, "steps": steps, "message": message,
        "preflight": preflight, "ready": ready, "console_ready": console_ready,
        "console_port": console_port, "finish_message": finish_message,
    }


# -- /data/ps5_autoloader/autoload.txt ---------------------------------------

def _clean_name(name):
    name = str(name or "").strip()
    if (
        not name or name != posixpath.basename(name) or "/" in name or "\\" in name
        or ".." in name or "?" in name or len(name) > 200 or any(ord(ch) < 32 for ch in name)
    ):
        raise AutoloaderError("Invalid payload file name.")
    if not name.lower().endswith(EXTENSIONS):
        raise AutoloaderError("Not a payload file (.elf, .bin or .self): %s" % name[:60])
    return name


def parse_autoload(text):
    """Return [{"name", "wait"}] from autoload.txt text (wait is ms after this payload).

    Same rules as the real autoloader: '#' starts a comment (to the end of the line),
    '@' lines are directives (for example @sync) and are not kept, '!<ms>' is a wait.
    """
    entries = []
    seen = set()
    for raw in str(text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("@"):
            continue
        if line.startswith("!"):
            digits = line[1:].strip()
            if digits.isdigit() and entries:
                entries[-1]["wait"] = max(0, min(MAX_WAIT_MS, int(digits)))
            continue
        if line != posixpath.basename(line) or "\\" in line or ".." in line or "?" in line:
            continue
        if not line.lower().endswith(EXTENSIONS) or line in seen:
            continue
        seen.add(line)
        entries.append({"name": line, "wait": 0})
    return entries


def dump_autoload(entries, folder=AUTOLOAD_DIR):
    lines = [
        "# Payloads for PS5 WebKit Autoloader (itsPLK/ps5-webkit-autoloader).",
        "# One file name per line, in load order. Files must be in %s." % folder,
        "# !<ms> waits that many milliseconds before the next payload.",
        "# Saved by PS5-AIO-Studio.",
        "",
    ]
    for entry in entries:
        lines.append(entry["name"])
        if entry.get("wait"):
            lines.append("!%d" % int(entry["wait"]))
    return "\n".join(lines).rstrip() + "\n"


def _library_payloads():
    settings.ensure_dirs()
    return sorted(
        name for name in os.listdir(settings.LIB_DIR)
        if name.lower().endswith(EXTENSIONS) and os.path.isfile(os.path.join(settings.LIB_DIR, name))
    )


def get_autoload(cfg):
    with ftpclient.PS5FTP(cfg) as client:
        text = client.read_text(AUTOLOAD_TXT, missing_ok=True)
        try:
            files = sorted(
                e["name"] for e in client.listdir(AUTOLOAD_DIR)
                if not e["dir"] and e["name"].lower().endswith(EXTENSIONS)
            )
        except ftpclient.FTPError:
            files = []
        try:
            ps5_payloads = sorted(
                e["name"] for e in client.listdir(PAYLOAD_DIR)
                if not e["dir"] and e["name"].lower().endswith(EXTENSIONS)
            )
        except ftpclient.FTPError:
            ps5_payloads = []
    return {
        "ok": True, "path": AUTOLOAD_TXT, "dir": AUTOLOAD_DIR,
        "exists": text is not None, "entries": parse_autoload(text),
        "files": files, "ps5_payloads": ps5_payloads, "library": _library_payloads(),
    }


def _usb_mount(mount):
    text = str(mount or "").strip()
    if not USB_MOUNT_RE.match(text):
        raise AutoloaderError("Pick a USB drive on the PS5 (usb0 to usb7).")
    return text


def save_autoload(cfg, raw_entries, destination="ps5", mount=""):
    """Write autoload.txt on the PS5 (/data/ps5_autoloader) or on a USB drive
    (/mnt/usbN/ps5_autoloader). Missing payloads are copied to that folder; copies that
    differ from the library or /data/nexHEN/payloads version are refreshed."""
    dest = str(destination or "ps5").strip().lower()
    if dest not in ("ps5", "usb"):
        raise AutoloaderError("Pick the PS5 or a USB drive for autoload.txt.")
    if dest == "usb":
        mount = _usb_mount(mount)
        target_dir = posixpath.join(mount, USB_DIR_NAME)
        target_txt = target_dir + "/autoload.txt"
    else:
        mount = ""
        target_dir = AUTOLOAD_DIR
        target_txt = AUTOLOAD_TXT
    if not isinstance(raw_entries, list):
        raise AutoloaderError("The payload list is not valid.")
    if len(raw_entries) > 100:
        raise AutoloaderError("Keep the autoload list to 100 payloads or fewer.")
    entries = []
    seen = set()
    for raw in raw_entries:
        if not isinstance(raw, dict):
            continue
        name = _clean_name(raw.get("name"))
        if name in seen:
            continue
        seen.add(name)
        try:
            wait = int(raw.get("wait") or 0)
        except (TypeError, ValueError):
            wait = 0
        entries.append({"name": name, "wait": max(0, min(MAX_WAIT_MS, wait))})

    copied = []
    updated = []
    library = {
        name: os.path.getsize(os.path.join(settings.LIB_DIR, name)) for name in _library_payloads()
    }
    with ftpclient.PS5FTP(cfg) as client:
        if dest == "usb":
            try:
                client.listdir(mount)
            except ftpclient.FTPError:
                raise AutoloaderError("The USB drive %s is not mounted on the PS5 now." % mount)
        try:
            present = {
                e["name"]: e.get("size") for e in client.listdir(target_dir) if not e["dir"]
            }
        except ftpclient.FTPError:
            present = {}
        try:
            ps5_payloads = {
                e["name"]: e.get("size") for e in client.listdir(PAYLOAD_DIR) if not e["dir"]
            }
        except ftpclient.FTPError:
            ps5_payloads = {}
        try:
            ps5_autoload = {
                e["name"]: e.get("size") for e in client.listdir(AUTOLOAD_DIR) if not e["dir"]
            }
        except ftpclient.FTPError:
            ps5_autoload = {}
        for entry in entries:
            name = entry["name"]
            if name in library:
                source, source_size = "library", library[name]
            elif name in ps5_payloads:
                source, source_size = "ps5", ps5_payloads[name]
            elif name in ps5_autoload:
                source, source_size = "autoload", ps5_autoload[name]
            else:
                source, source_size = None, None
            if name in present:
                if source is None:
                    continue  # only on the PS5: keep the copy that is already there
                have = present[name]
                if have is not None and source_size is not None and int(have) == int(source_size):
                    continue  # same file size: already up to date
            elif source is None:
                raise AutoloaderError(
                    "Cannot find %s on the PS5 (%s) or in your payload library." % (name, PAYLOAD_DIR)
                )
            if source == "library":
                client.upload(os.path.join(settings.LIB_DIR, name), target_dir + "/" + name, ensure_parent=True)
            else:
                remote_src = (PAYLOAD_DIR if source == "ps5" else AUTOLOAD_DIR) + "/" + name
                settings.ensure_dirs()
                tmp = os.path.join(settings.TMP_DIR, uuid.uuid4().hex + ".bin")
                try:
                    client.download(remote_src, tmp)
                    client.upload(tmp, target_dir + "/" + name, ensure_parent=True)
                finally:
                    if os.path.exists(tmp):
                        try:
                            os.remove(tmp)
                        except OSError:
                            pass
            if name in present:
                updated.append(name)
            else:
                copied.append(name)
            present[name] = source_size
        client.write_text(target_txt, dump_autoload(entries, target_dir), ensure_parent=True)
    if entries:
        message = "autoload.txt saved to %s with %d payload(s)." % (target_txt, len(entries))
    else:
        message = "autoload.txt saved empty to %s. The autoloader will start Payload Manager instead." % target_txt
    if copied:
        message += " Copied %d file(s) to %s." % (len(copied), target_dir)
    if updated:
        message += " Updated %d file(s) in %s." % (len(updated), target_dir)
    out = {
        "ok": True, "message": message, "entries": entries, "copied": copied,
        "updated": updated, "path": target_txt, "dir": target_dir, "destination": dest,
    }
    if dest == "usb":
        out["mount"] = mount
    return out


# -- one-press autoload package ----------------------------------------------

# Roles in load order. The first payload on the PS5 or in the library that fits
# a role goes into autoload.txt. Waits are milliseconds after that payload.
PACKAGE_RULES = (
    ("nexHEN", 5000, re.compile(r"^nexhen[a-z0-9._-]*\.(elf|bin|self)$", re.I)),
    ("Payload Manager", 1500, re.compile(r"^(pldmgrx?|payload[-_]?manager)[a-z0-9._-]*\.(elf|bin|self)$", re.I)),
    ("FTP server", 1000, re.compile(r"^ftpsrv[a-z0-9._-]*\.(elf|bin|self)$", re.I)),
    ("Shell server", 1000, re.compile(r"^shsrv[a-z0-9._-]*\.(elf|bin|self)$", re.I)),
    ("Kernel log server", 1000, re.compile(r"^klogsrv[a-z0-9._-]*\.(elf|bin|self)$", re.I)),
    ("Web server", 0, re.compile(r"^websrv[a-z0-9._-]*\.(elf|bin|self)$", re.I)),
)


def package_entries(auto):
    """Build the autoload list from a get_autoload() result.

    The PS5 folder /data/nexHEN/payloads is checked before the local library.
    One payload per role, in the fixed load order. nexHEN gets a 5000 ms wait so
    its services start before the next payload.
    """
    auto = auto or {}
    ps5_names = list(auto.get("ps5_payloads") or [])
    lib_names = list(auto.get("library") or [])
    names = []
    for name in ps5_names + lib_names:
        if name not in names:
            names.append(name)
    entries = []
    used = set()
    for role, wait, pattern in PACKAGE_RULES:
        for name in names:
            if name in used or not pattern.match(name):
                continue
            entries.append({
                "name": name, "role": role, "wait": wait,
                "where": "ps5" if name in ps5_names else "library",
            })
            used.add(name)
            break
    return entries


def package_plan(cfg, enabled=True):
    """Show what the autoload package will write, without changing the PS5."""
    auto = get_autoload(cfg)
    entries = package_entries(auto)
    return {
        "ok": True, "enabled": bool(enabled), "entries": entries, "found": bool(entries),
        "path": AUTOLOAD_TXT, "exists": bool(auto.get("exists")),
        "current": auto.get("entries") or [],
        "files": auto.get("files") or [],
        "library": auto.get("library") or [],
        "ps5_payloads": auto.get("ps5_payloads") or [],
        "message": (
            "The autoload package is on. It saves %d payload(s) to autoload.txt." % len(entries)
            if entries else
            "No nexHEN, Payload Manager or server payloads were found in /data/nexHEN/payloads or your library."
        ),
    }


def remove_autoload(cfg):
    """Remove /data/ps5_autoloader/autoload.txt so the autoloader starts Payload Manager.

    Payload files in /data/ps5_autoloader are not changed.
    """
    with ftpclient.PS5FTP(cfg) as client:
        size = client.remote_size(AUTOLOAD_TXT)
        if size is None:
            return {
                "ok": True, "removed": False, "path": AUTOLOAD_TXT, "enabled": False,
                "message": "There was no autoload.txt on the PS5. Payload files are not changed.",
            }
        client.delete(AUTOLOAD_TXT)
    return {
        "ok": True, "removed": True, "path": AUTOLOAD_TXT, "enabled": False,
        "message": (
            "Removed /data/ps5_autoloader/autoload.txt. The autoloader starts Payload Manager instead "
            "of your autoload list. Payload files in /data/ps5_autoloader are not changed."
        ),
    }


def save_package(cfg, enabled=True):
    """Save the one-press autoload package, or remove autoload.txt when it is off."""
    if not isinstance(enabled, bool):
        raise AutoloaderError("The autoload package setting must be on or off.")
    if not enabled:
        return remove_autoload(cfg)
    auto = get_autoload(cfg)
    entries = package_entries(auto)
    if not entries:
        raise AutoloaderError(
            "No nexHEN, Payload Manager or server payloads were found in /data/nexHEN/payloads or your "
            "library. Install nexHEN from the Store first, or turn the autoload package off."
        )
    result = save_autoload(cfg, [{"name": e["name"], "wait": e["wait"]} for e in entries])
    result["enabled"] = True
    result["package"] = entries
    result["message"] = "Autoload package saved: %s. %s" % (
        ", ".join(e["name"] for e in entries), result.get("message") or ""
    )
    return result
