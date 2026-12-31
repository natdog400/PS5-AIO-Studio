#!/usr/bin/env python3
"""PS5-AIO-Studio Launcher - start and stop PS5-AIO-Studio and the host tool.

Double-click launcher.cmd, or run:  python launcher.py
Command line:  python launcher.py --status   (print the status)
               python launcher.py --stop     (stop the host tool and the app)
"""

import argparse
import ctypes
import json
import os
import queue
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser

try:
    from ps5link import settings as _settings

    ROOT = _settings.ROOT
    DATA_DIR = _settings.DATA_DIR
except Exception:  # pragma: no cover - only when ps5link is not next to launcher.py
    ROOT = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
    DATA_DIR = (
        os.environ.get("PS5_AIO_STUDIO_DATA")
        or os.environ.get("PROSPERO_STUDIO_DATA")
        or os.path.join(ROOT, "data")
    )
FROZEN = bool(getattr(sys, "frozen", False))
BASE_DIR = os.path.dirname(os.path.abspath(sys.executable)) if FROZEN else ROOT
HOST = "127.0.0.1"
DEFAULT_PORT = 8765
PORT = int(
    os.environ.get("PS5_AIO_STUDIO_PORT")
    or os.environ.get("PROSPERO_STUDIO_PORT")
    or DEFAULT_PORT
)
BASE = "http://%s:%d" % (HOST, PORT)
LOG_PATH = os.path.join(DATA_DIR, "launcher.log")
LAUNCHER_TITLE = "PS5-AIO-Studio Launcher"


def _out(text, err=False):
    """Print to the console when there is one (a windowed .exe has no console)."""
    stream = sys.stderr if err else sys.stdout
    if stream is None:
        return
    try:
        print(text, file=stream, flush=True)
    except OSError:
        pass


def configure_port(port):
    """Use another local port for the app server (default 8765, or PS5_AIO_STUDIO_PORT)."""
    global PORT, BASE
    try:
        value = int(port)
    except (TypeError, ValueError) as exc:
        raise ValueError("The port must be a number between 1 and 65535.") from exc
    if not 1 <= value <= 65535:
        raise ValueError("The port must be a number between 1 and 65535.")
    PORT = value
    BASE = "http://%s:%d" % (HOST, PORT)


def _req(path, method="GET", body=None, timeout=4.0):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"X-Studio": "1"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            raw = res.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8", "replace"))
            message = payload.get("error") or ("HTTP %s" % exc.code)
        except Exception:
            message = "HTTP %s" % exc.code
        raise RuntimeError(message) from exc
    except (urllib.error.URLError, OSError) as exc:
        raise RuntimeError("Cannot reach PS5-AIO-Studio at %s. [%s]" % (BASE, exc)) from exc
    return json.loads(raw) if raw else {}


def app_status():
    """Return {running, config, status, host, error} for the local app server."""
    try:
        return {
            "running": True,
            "config": _req("/api/config"),
            "status": _req("/api/status"),
            "host": _req("/api/autoloader/host"),
            "error": "",
        }
    except Exception as exc:
        return {"running": False, "config": None, "status": None, "host": None, "error": str(exc)}


def host_action(action):
    """Start or stop the WebKit Autoloader host tool through the running app.

    Start downloads the .py host tool first when it is not on this PC yet.
    """
    if action not in ("start", "stop"):
        raise ValueError("Unknown host action.")
    if action == "start":
        host = app_status().get("host") or {}
        if not host.get("ok"):
            raise RuntimeError("Start PS5-AIO-Studio first.")
        if host.get("running"):
            return host
        if not host.get("downloaded"):
            _req("/api/autoloader/host/download", method="POST", body={"kind": "py"}, timeout=90.0)
        info = _req("/api/autoloader/host/start", method="POST", body={}, timeout=30.0)
        if not info.get("running"):
            lines = [line.strip() for line in str(info.get("log") or "").splitlines() if line.strip()]
            detail = lines[-1] if lines else "it did not stay running"
            raise RuntimeError("Host tool did not start: %s" % detail[:180])
        return info
    return _req("/api/autoloader/host/stop", method="POST", body={}, timeout=20.0)


class AppProcess:
    """Start and stop this PC's PS5-AIO-Studio server."""

    def __init__(self):
        self.proc = None

    def start(self):
        if app_status()["running"]:
            return True
        os.makedirs(DATA_DIR, exist_ok=True)
        log = open(LOG_PATH, "ab")
        env = os.environ.copy()
        env["PS5_AIO_STUDIO_DATA"] = DATA_DIR
        if FROZEN:
            # A new instance of the one-file .exe must unpack its own copy of the bundled
            # files (web/, catalog.json, ...). Without this flag it shares the launcher's
            # temp folder, and that folder is deleted when the launcher exits.
            env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
            cmd = [sys.executable, "--run-app", "--no-browser", "--port", str(PORT)]
        else:
            cmd = [sys.executable, os.path.join(ROOT, "app.py"), "--no-browser", "--port", str(PORT)]
        try:
            kwargs = {
                "cwd": BASE_DIR,
                "stdin": subprocess.DEVNULL,
                "stdout": log,
                "stderr": subprocess.STDOUT,
                "env": env,
            }
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self.proc = subprocess.Popen(cmd, **kwargs)
        finally:
            log.close()
        # The one-file .exe unpacks itself first, which can take a while on a cold start.
        deadline = time.time() + (60.0 if FROZEN else 14.0)
        while time.time() < deadline:
            if app_status()["running"]:
                return True
            if self.proc.poll() is not None:
                return False
            time.sleep(0.25)
        return app_status()["running"]

    def stop(self):
        """Stop the host tool and the app server (also when started from start.cmd)."""
        try:
            host_action("stop")
        except Exception:
            pass
        try:
            _req("/api/app/shutdown", method="POST", body={}, timeout=4.0)
        except Exception:
            pass
        deadline = time.time() + 6.0
        while time.time() < deadline and app_status()["running"]:
            time.sleep(0.2)
        if self.proc is not None:
            try:
                if self.proc.poll() is None:
                    self.proc.terminate()
                    try:
                        self.proc.wait(timeout=4.0)
                    except subprocess.TimeoutExpired:
                        self.proc.kill()
            except OSError:
                pass
            self.proc = None
        return not app_status()["running"]


def _host_line(info):
    if not info or not info.get("ok"):
        return "Host tool: unknown (start PS5-AIO-Studio first)"
    if info.get("running"):
        return "Host tool: running (DNS 53, HTTPS 443, PC address %s)" % (info.get("lan_ip") or "?")
    if info.get("downloaded"):
        return "Host tool: stopped (ready: %s)" % (info.get("tool") or "downloaded")
    return "Host tool: not downloaded yet (Start host tool downloads it)"


def _ps5_line(state):
    cfg = state.get("config") or {}
    host = str(cfg.get("host") or "").strip()
    if not host:
        return "PS5: no address set (open PS5-AIO-Studio, then Settings)"
    services = (state.get("status") or {}).get("services") or []
    if not services:
        return "PS5 at %s: no answer from the services" % host
    on = [s.get("label") or s.get("id") for s in services if s.get("up")]
    if len(on) == len(services):
        return "PS5 at %s: all %d services on" % (host, len(on))
    return "PS5 at %s: %d of %d services on" % (host, len(on), len(services))


def _launcher_windows():
    """Visible launcher windows on Windows: list of (hwnd, pid, exe path)."""
    if os.name != "nt":
        return []
    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user32.GetWindowTextLengthW.restype = ctypes.c_int
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.EnumWindows.argtypes = [enum_proc, wintypes.LPARAM]
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
        ]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        found = []

        def each(hwnd, _lparam):
            try:
                if not user32.IsWindowVisible(hwnd):
                    return True
                size = user32.GetWindowTextLengthW(hwnd)
                if size <= 0:
                    return True
                title = ctypes.create_unicode_buffer(size + 1)
                user32.GetWindowTextW(hwnd, title, size + 1)
                if title.value != LAUNCHER_TITLE:
                    return True
                pid = wintypes.DWORD(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                path = ""
                if pid.value:
                    handle = kernel32.OpenProcess(0x1000, False, pid.value)
                    if handle:
                        try:
                            name_size = wintypes.DWORD(1024)
                            name = ctypes.create_unicode_buffer(name_size.value)
                            if kernel32.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(name_size)):
                                path = name.value
                        finally:
                            kernel32.CloseHandle(handle)
                found.append((hwnd, int(pid.value), path))
            except Exception:
                pass
            return True

        user32.EnumWindows(enum_proc(each), 0)
        return found
    except Exception:
        return []


def _close_window(hwnd):
    """Ask a window to close, the same as pressing its close button."""
    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.PostMessageW(hwnd, 0x0010, 0, 0)   # WM_CLOSE
        return True
    except Exception:
        return False


def replace_old_launcher(port=None):
    """Close launcher windows of an older .exe after a self-update and open this .exe's launcher.

    Called by the new app server when it starts. When only launcher windows of the same
    .exe are open (a normal start), it does nothing. Returns the number of old windows closed.
    """
    if os.name != "nt" or not FROZEN:
        return 0
    mine = os.path.normcase(os.path.abspath(sys.executable))
    wins = _launcher_windows()
    old = [w for w in wins if w[2] and os.path.normcase(os.path.abspath(w[2])) != mine]
    if not old:
        return 0
    same = [w for w in wins if w[2] and os.path.normcase(os.path.abspath(w[2])) == mine]
    for hwnd, _pid, _path in old:
        _close_window(hwnd)
    if not same:
        cmd = [sys.executable]
        if port:
            cmd += ["--port", str(int(port))]
        env = os.environ.copy()
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        kwargs = {
            "cwd": BASE_DIR,
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "env": env,
            "close_fds": True,
        }
        kwargs["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
        try:
            subprocess.Popen(cmd, **kwargs)
        except OSError:
            pass
    return len(old)


def run_gui():
    try:
        import tkinter as tk
        from tkinter import font as tkfont
    except Exception as exc:  # pragma: no cover - depends on the Python build
        _out("Cannot open the launcher window: %s" % exc, err=True)
        _out("On Linux, install tkinter (for example: sudo apt install python3-tk).")
        _out("Or start PS5-AIO-Studio without the launcher: python app.py")
        return 1

    P = {
        "bg": "#060a16", "card": "#101731", "card_line": "#232e58",
        "text": "#eef1fb", "muted": "#8f9cc0", "dim": "#6d7aa0",
        "accent": "#6d8bff", "accent_hi": "#8b9dff", "accent2": "#a26bff",
        "cyan": "#38d3f5", "good": "#3ce0a0", "bad": "#ff7185", "warn": "#ffc56b",
    }
    BUTTONS = {
        # fill, hover fill, text, border
        "primary": ("#6d8bff", "#8498ff", "#ffffff", "#6d8bff"),
        "good": ("#1b8a66", "#23a57c", "#ffffff", "#1b8a66"),
        "soft": ("#171f3d", "#222e59", "#dfe6ff", "#2c3868"),
        "blue": ("#26346f", "#324590", "#e6ebff", "#3a4b9c"),
        "danger": ("#3a1926", "#4d2133", "#ffb9c6", "#6b2b3d"),
    }
    OFF = ("#0f1631", "#5a668c", "#1b2445")
    PILLS = {
        "good": ("#0e2b25", "#23604f", "#3ce0a0"),
        "bad": ("#30141d", "#6b2a3c", "#ff7185"),
        "warn": ("#2e2513", "#6a5526", "#ffc56b"),
        "plain": ("#131b38", "#2a3562", "#8f9cc0"),
    }
    MSG_COLORS = {"muted": P["muted"], "good": P["good"], "bad": P["bad"], "warn": P["warn"]}

    def app_version():
        try:
            from ps5link import __version__

            if __version__:
                return str(__version__)
        except Exception:
            pass
        try:
            with open(os.path.join(ROOT, "ps5link", "__init__.py"), "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("__version__"):
                        return line.split("=", 1)[1].strip().strip("\"'")
        except (OSError, IndexError):
            pass
        return ""

    app = AppProcess()
    root = tk.Tk()
    root.title(LAUNCHER_TITLE)
    root.geometry("660x624")
    root.minsize(600, 610)
    root.configure(bg=P["bg"])
    icon_path = os.path.join(ROOT, "assets", "ps5-aio-studio.ico")
    if os.path.exists(icon_path):
        try:
            root.iconbitmap(default=icon_path)
        except Exception:
            try:
                root.iconbitmap(icon_path)
            except Exception:
                pass
    try:
        families = set(tkfont.families(root))
    except Exception:
        families = set()

    def pick(*names):
        for name in names:
            if name in families:
                return name
        return names[-1]

    UI = pick("Segoe UI Variable Display", "Segoe UI", "SF Pro Display", "Helvetica Neue", "Inter", "DejaVu Sans")
    MONO = pick("Cascadia Mono", "Consolas", "SF Mono", "Menlo", "DejaVu Sans Mono", "Courier New")

    canvas = tk.Canvas(root, bg=P["bg"], highlightthickness=0, bd=0)
    canvas.pack(fill="both", expand=True)

    state = {"status": None, "busy": False, "polling": False, "msg": "Ready.", "msg_kind": "muted"}
    ui = {}
    bg_cache = {}
    tasks = queue.Queue()

    def rpts(x1, y1, x2, y2, r):
        r = max(0.0, min(r, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
        return [
            x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
            x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
        ]

    def rrect(x1, y1, x2, y2, r, **kw):
        return canvas.create_polygon(rpts(x1, y1, x2, y2, r), smooth=True, splinesteps=24, **kw)

    def make_bg(w, h):
        sw, sh = max(2, (w + 3) // 4), max(2, (h + 3) // 4)
        key = (sw, sh)
        if key in bg_cache:
            return bg_cache[key]
        img = tk.PhotoImage(width=sw, height=sh)
        top = (6, 10, 22)
        bot = (10, 17, 40)
        rows = []
        for y in range(sh):
            ty = y / max(1, sh - 1)
            row = []
            for x in range(sw):
                tx = x / max(1, sw - 1)
                r = top[0] + (bot[0] - top[0]) * ty
                g = top[1] + (bot[1] - top[1]) * ty
                b = top[2] + (bot[2] - top[2]) * ty
                d1 = ((tx - 0.88) ** 2 + (ty - 0.02) ** 2) ** 0.5
                i1 = max(0.0, 1.0 - d1 / 0.62) ** 2
                r += 58 * i1
                g += 74 * i1
                b += 180 * i1
                d2 = ((tx - 0.06) ** 2 + (ty - 0.97) ** 2) ** 0.5
                i2 = max(0.0, 1.0 - d2 / 0.66) ** 2
                r += 100 * i2
                g += 48 * i2
                b += 164 * i2
                d3 = ((tx - 0.5) ** 2 + (ty - 0.42) ** 2) ** 0.5
                i3 = max(0.0, 1.0 - d3 / 0.5) ** 2
                r += 10 * i3
                g += 36 * i3
                b += 56 * i3
                row.append("#%02x%02x%02x" % (
                    min(255, int(r)), min(255, int(g)), min(255, int(b)),
                ))
            rows.append("{" + " ".join(row) + "}")
        img.put(" ".join(rows))
        img = img.zoom(4, 4)
        bg_cache[key] = img
        return img

    def add_dot(x, y):
        glow = canvas.create_oval(x - 9, y - 9, x + 9, y + 9, fill=P["card"], outline="")
        dot = canvas.create_oval(x - 4.5, y - 4.5, x + 4.5, y + 4.5, fill=P["dim"], outline="")
        return glow, dot

    def set_dot(info, color, glow_color):
        canvas.itemconfigure(info[0], fill=glow_color)
        canvas.itemconfigure(info[1], fill=color)

    def add_pill(x_right, y):
        tid = canvas.create_text(x_right - 10, y, text="", anchor="e", fill=P["muted"], font=(UI, 8, "bold"))
        rid = rrect(0, y - 10, 1, y + 10, 10, fill=P["card"], outline=P["card_line"])
        canvas.tag_lower(rid, tid)
        return {"rect": rid, "text": tid, "y": y}

    def set_pill(info, text, kind="plain"):
        fg = PILLS[kind][2]
        canvas.itemconfigure(info["text"], text=text, fill=fg)
        bbox = canvas.bbox(info["text"])
        if not bbox:
            return
        pad = 9
        y = info["y"]
        canvas.coords(info["rect"], *rpts(bbox[0] - pad, y - 10, bbox[2] + pad, y + 10, 10))
        canvas.itemconfigure(info["rect"], fill=PILLS[kind][0], outline=PILLS[kind][1])
        canvas.tag_lower(info["rect"], info["text"])

    def add_button(key, x, y, bw, bh, text, style, action):
        fill, _hover, fg, border = BUTTONS[style]
        tag = "b_" + key
        rid = rrect(x, y, x + bw, y + bh, 11, fill=fill, outline=border, width=1, tags=("btn", tag))
        tid = canvas.create_text(x + bw / 2, y + bh / 2, text=text, fill=fg, font=(UI, 10, "bold"), tags=("btn", tag))
        ui["buttons"][key] = {
            "rect": rid, "text": tid, "text_value": text, "style": style,
            "action": action, "enabled": False,
        }
        canvas.tag_bind(tag, "<Enter>", lambda _e, k=key: hover_button(k, True))
        canvas.tag_bind(tag, "<Leave>", lambda _e, k=key: hover_button(k, False))
        canvas.tag_bind(tag, "<Button-1>", lambda _e, k=key: click_button(k))

    def paint_button(key):
        b = ui["buttons"][key]
        if b["enabled"]:
            fill, hover, fg, border = BUTTONS[b["style"]]
            if ui.get("hover") == key:
                fill = hover
        else:
            fill, fg, border = OFF
        canvas.itemconfigure(b["rect"], fill=fill, outline=border)
        canvas.itemconfigure(b["text"], fill=fg)

    def hover_button(key, on):
        b = ui.get("buttons", {}).get(key)
        if not b:
            return
        if on:
            ui["hover"] = key
        elif ui.get("hover") == key:
            ui["hover"] = None
        paint_button(key)
        hov = ui.get("hover")
        hb = ui["buttons"].get(hov) if hov else None
        canvas.configure(cursor="hand2" if (hb and hb["enabled"] and not state["busy"]) else "")

    def click_button(key):
        b = ui.get("buttons", {}).get(key)
        if not b or not b["enabled"] or state["busy"]:
            return
        b["action"]()

    def set_msg(text, kind="muted"):
        state["msg"] = text
        state["msg_kind"] = kind
        refresh_view()

    def refresh_view():
        if not ui.get("built"):
            return
        st = state["status"]
        running = bool(st and st.get("running"))
        host = (st or {}).get("host") if running else None
        host_ok = bool(host and host.get("ok"))
        host_running = bool(host_ok and host.get("running"))
        host_ready = bool(host_ok and host.get("downloaded"))
        busy = state["busy"]
        checking = st is None

        canvas.itemconfigure(ui["url"], text=BASE + "/")
        if checking and not busy:
            set_pill(ui["app_pill"], "Checking", "plain")
            set_dot(ui["app_dot"], P["dim"], "#182242")
            canvas.itemconfigure(ui["ps5"], text="Checking the local app...", fill=P["muted"])
        elif running:
            set_pill(ui["app_pill"], "Running", "good")
            set_dot(ui["app_dot"], P["good"], "#123a31")
            canvas.itemconfigure(ui["ps5"], text=_ps5_line(st), fill=P["muted"])
        else:
            set_pill(ui["app_pill"], "Stopped", "bad")
            set_dot(ui["app_dot"], P["bad"], "#3a1a25")
            canvas.itemconfigure(ui["ps5"], text="Not running. Press Start to open the app on this PC.", fill=P["muted"])

        if not running:
            set_pill(ui["host_pill"], "With app", "plain")
            set_dot(ui["host_dot"], P["dim"], "#182242")
            canvas.itemconfigure(ui["host_note"], text="Serves the WebKit Autoloader page to your PS5 (User's Guide).")
        elif host_running:
            set_pill(ui["host_pill"], "Running", "good")
            set_dot(ui["host_dot"], P["good"], "#123a31")
            lan = (host or {}).get("lan_ip") or "this PC"
            canvas.itemconfigure(
                ui["host_note"],
                text="Running. Set the PS5 DNS to %s and open Settings > User's Guide." % lan,
            )
        elif host_ready:
            set_pill(ui["host_pill"], "Stopped", "warn")
            set_dot(ui["host_dot"], P["warn"], "#3a2f18")
            canvas.itemconfigure(ui["host_note"], text="Ready. Start it, then set the PS5 DNS to this PC and open Settings > User's Guide.")
        else:
            set_pill(ui["host_pill"], "Not downloaded", "plain")
            set_dot(ui["host_dot"], P["dim"], "#182242")
            canvas.itemconfigure(ui["host_note"], text="Start host tool downloads it, then serves the WebKit Autoloader page to your PS5 (User's Guide).")

        canvas.itemconfigure(ui["msg"], text=state["msg"], fill=MSG_COLORS.get(state["msg_kind"], P["muted"]))

        enabled = {
            "start": not running and not busy,
            "open": running and not busy,
            "stop": running and not busy,
            "close_all": not busy,
            "host_start": running and not host_running and not busy,
            "host_stop": running and host_running and not busy,
        }
        if ui["buttons"]:
            for key, b in ui["buttons"].items():
                b["enabled"] = bool(enabled.get(key))
                paint_button(key)
            hov = ui.get("hover")
            hb = ui["buttons"].get(hov) if hov else None
            canvas.configure(cursor="hand2" if (hb and hb["enabled"] and not busy) else "")

    def build_ui():
        w = max(1, canvas.winfo_width())
        h = max(1, canvas.winfo_height())
        canvas.delete("all")
        ui.clear()
        ui["built"] = False
        ui["buttons"] = {}
        ui["hover"] = None

        bg = make_bg(w, h)
        ui["bg"] = canvas.create_image(0, 0, anchor="nw", image=bg)

        m = 24
        # Header
        brand = rrect(m, 24, m + 46, 70, 13, fill=P["accent"], outline=P["accent_hi"], width=1)
        glint = canvas.create_line(m + 8, 30, m + 38, 30, fill=P["accent_hi"], width=1)
        canvas.create_text(m + 23, 48, text="PS", fill="#ffffff", font=(UI, 13, "bold"))
        canvas.create_text(m + 60, 36, text="PS5-AIO-Studio", anchor="w", fill=P["text"], font=(UI, 19, "bold"))
        canvas.create_text(m + 60, 61, text="PS5 homebrew manager for this PC", anchor="w", fill=P["muted"], font=(UI, 9))
        ui["ver_pill"] = add_pill(w - m, 47)
        version = app_version()
        set_pill(ui["ver_pill"], ("v%s  \u00b7  PS5 only" % version) if version else "PS5 only", "plain")

        card_x1, card_x2 = m, w - m
        inner_x1, inner_x2 = card_x1 + 20, card_x2 - 20
        wrap = max(200, inner_x2 - inner_x1)

        # PS5-AIO-Studio card
        app_y = 92
        app_h = 268
        app_y2 = app_y + app_h
        rrect(card_x1, app_y, card_x2 + 1, app_y2, 16, fill=P["card"], outline=P["card_line"], width=1)
        ui["app_dot"] = add_dot(inner_x1 + 7, app_y + 34)
        canvas.create_text(inner_x1 + 23, app_y + 34, text="PS5-AIO-Studio", anchor="w", fill=P["text"], font=(UI, 12, "bold"))
        ui["app_pill"] = add_pill(inner_x2, app_y + 33)
        ui["url"] = canvas.create_text(inner_x1, app_y + 63, text=BASE + "/", anchor="w", fill=P["dim"], font=(MONO, 9))
        ui["ps5"] = canvas.create_text(inner_x1, app_y + 82, text="", anchor="nw", width=wrap, fill=P["muted"], font=(UI, 9))
        canvas.create_line(inner_x1, app_y + 140, inner_x2, app_y + 140, fill=P["card_line"])
        gap = 10
        bw = (inner_x2 - inner_x1 - gap) / 2.0
        row1 = app_y + 154
        row2 = row1 + 50
        add_button("start", inner_x1, row1, bw, 40, "Start PS5-AIO-Studio", "primary", act_start)
        add_button("open", inner_x1 + bw + gap, row1, bw, 40, "Open in browser", "good", act_open)
        add_button("stop", inner_x1, row2, bw, 40, "Stop PS5-AIO-Studio", "soft", act_stop)
        add_button("close_all", inner_x1 + bw + gap, row2, bw, 40, "Stop all and close", "danger", act_close_all)

        # Host tool card
        host_y = app_y2 + 16
        host_h = 186
        host_y2 = host_y + host_h
        rrect(card_x1, host_y, card_x2 + 1, host_y2, 16, fill=P["card"], outline=P["card_line"], width=1)
        ui["host_dot"] = add_dot(inner_x1 + 7, host_y + 34)
        canvas.create_text(inner_x1 + 23, host_y + 34, text="Autoloader host tool", anchor="w", fill=P["text"], font=(UI, 12, "bold"))
        ui["host_pill"] = add_pill(inner_x2, host_y + 33)
        ui["host_note"] = canvas.create_text(inner_x1, host_y + 54, text="", anchor="nw", width=wrap, fill=P["muted"], font=(UI, 9))
        canvas.create_line(inner_x1, host_y + 104, inner_x2, host_y + 104, fill=P["card_line"])
        add_button("host_start", inner_x1, host_y + 118, bw, 40, "Start host tool", "blue", lambda: act_host("start"))
        add_button("host_stop", inner_x1 + bw + gap, host_y + 118, bw, 40, "Stop host tool", "blue", lambda: act_host("stop"))

        # Footer
        foot_y = min(h - 20, host_y2 + 22)
        ui["msg"] = canvas.create_text(m, foot_y, text=state["msg"], anchor="w", fill=P["muted"], font=(UI, 9))
        canvas.create_text(w - m, foot_y, text="Local only  \u00b7  port %d" % PORT, anchor="e", fill=P["dim"], font=(UI, 8))

        ui["built"] = True
        refresh_view()

    def finish_task(fn):
        def run():
            state["busy"] = False
            fn()
            refresh_view()
        tasks.put(run)

    def run_task(work, on_done):
        if state["busy"]:
            return
        state["busy"] = True
        refresh_view()

        def worker():
            result = None
            error = None
            try:
                result = work()
            except Exception as exc:
                error = exc

            def done():
                if error is not None:
                    set_msg(str(error), "bad")
                else:
                    on_done(result)
            finish_task(done)

        threading.Thread(target=worker, daemon=True).start()

    def act_start():
        set_msg("Starting PS5-AIO-Studio...")
        run_task(
            lambda: app.start(),
            lambda ok: set_msg(
                "PS5-AIO-Studio is running." if ok else "Could not start. Check data/launcher.log.",
                "good" if ok else "bad",
            ),
        )

    def act_stop():
        set_msg("Stopping PS5-AIO-Studio...")
        run_task(
            lambda: app.stop(),
            lambda ok: set_msg(
                "PS5-AIO-Studio stopped." if ok else "The app did not stop in time.",
                "good" if ok else "bad",
            ),
        )

    def act_open():
        webbrowser.open(BASE + "/")
        set_msg("Opened %s/ in your browser." % BASE)

    def act_host(action):
        set_msg("Starting the host tool..." if action == "start" else "Stopping the host tool...")

        def work():
            try:
                host_action(action)
                return True, ""
            except Exception as exc:
                return False, str(exc)

        def done(result):
            ok, err = result
            if ok:
                set_msg("Host tool started." if action == "start" else "Host tool stopped.", "good")
            else:
                set_msg("Host tool: " + err, "bad")

        run_task(work, done)

    def act_close_all():
        set_msg("Stopping all related processes...")

        def done(ok):
            if ok:
                set_msg("All stopped.")
                root.after(600, root.destroy)
            else:
                set_msg("Some processes did not stop. Check Task Manager.", "bad")

        run_task(lambda: app.stop(), done)

    def pump():
        try:
            while True:
                tasks.get_nowait()()
        except queue.Empty:
            pass
        try:
            root.after(50, pump)
        except Exception:
            pass

    def poll():
        if not state["polling"] and not state["busy"]:
            state["polling"] = True

            def worker():
                try:
                    st = app_status()
                except Exception:
                    st = None

                def done():
                    state["polling"] = False
                    if st is not None and not state["busy"]:
                        state["status"] = st
                        refresh_view()

                tasks.put(done)

            threading.Thread(target=worker, daemon=True).start()
        root.after(2000, poll)

    resize = {"id": None}

    def on_configure(event):
        if event.widget is not canvas:
            return
        if resize["id"]:
            try:
                root.after_cancel(resize["id"])
            except Exception:
                pass
        resize["id"] = root.after(80, build_ui)

    canvas.bind("<Configure>", on_configure)
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    build_ui()
    pump()
    root.after(30, poll)
    root.mainloop()
    return 0


def run_app_server(argv):
    """Run the PS5-AIO-Studio web server in this process (used by the .exe)."""
    try:
        import app as studio_app
    except Exception as exc:
        _out("Cannot start PS5-AIO-Studio: %s" % exc, err=True)
        return 1
    return studio_app.main(argv)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--run-app" in argv:
        argv.remove("--run-app")
        return run_app_server(argv)
    parser = argparse.ArgumentParser(description="PS5-AIO-Studio Launcher.")
    parser.add_argument("--status", action="store_true", help="Print the status as JSON and exit.")
    parser.add_argument("--stop", action="store_true", help="Stop the host tool and the app, then exit.")
    parser.add_argument("--start", action="store_true", help="Start the app, then exit.")
    parser.add_argument("--port", type=int, default=None,
                        help="Local port of the app server (default: 8765, or env PS5_AIO_STUDIO_PORT).")
    args = parser.parse_args(argv)
    if args.port is not None:
        try:
            configure_port(args.port)
        except ValueError as exc:
            parser.error(str(exc))
    if args.status:
        _out(json.dumps(app_status(), indent=2))
        return 0
    if args.stop:
        ok = AppProcess().stop()
        _out("Stopped." if ok else "The app is still running.")
        return 0 if ok else 1
    if args.start:
        ok = AppProcess().start()
        _out("PS5-AIO-Studio is running at %s" % BASE + "/" if ok else "Could not start. Check %s" % LOG_PATH)
        return 0 if ok else 1
    return run_gui()


if __name__ == "__main__":
    sys.exit(main())
