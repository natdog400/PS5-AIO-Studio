#!/usr/bin/env python3
"""Prospero Studio Launcher - start and stop Prospero Studio and the host tool.

Double-click launcher.cmd, or run:  python launcher.py
Command line:  python launcher.py --status   (print the status)
               python launcher.py --stop     (stop the host tool and the app)
"""

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
HOST = "127.0.0.1"
DEFAULT_PORT = 8765
PORT = int(os.environ.get("PROSPERO_STUDIO_PORT") or DEFAULT_PORT)
BASE = "http://%s:%d" % (HOST, PORT)
DATA_DIR = os.environ.get("PROSPERO_STUDIO_DATA") or os.path.join(ROOT, "data")
LOG_PATH = os.path.join(DATA_DIR, "launcher.log")


def configure_port(port):
    """Use another local port for the app server (default 8765, or PROSPERO_STUDIO_PORT)."""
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
        raise RuntimeError("Cannot reach Prospero Studio at %s. [%s]" % (BASE, exc)) from exc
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
            raise RuntimeError("Start Prospero Studio first.")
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
    """Start and stop this PC's Prospero Studio server."""

    def __init__(self):
        self.proc = None

    def start(self):
        if app_status()["running"]:
            return True
        os.makedirs(DATA_DIR, exist_ok=True)
        log = open(LOG_PATH, "ab")
        try:
            kwargs = {
                "cwd": ROOT,
                "stdin": subprocess.DEVNULL,
                "stdout": log,
                "stderr": subprocess.STDOUT,
            }
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self.proc = subprocess.Popen(
                [sys.executable, os.path.join(ROOT, "app.py"), "--no-browser", "--port", str(PORT)],
                **kwargs,
            )
        finally:
            log.close()
        deadline = time.time() + 14.0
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
        return "Host tool: unknown (start Prospero Studio first)"
    if info.get("running"):
        return "Host tool: running (DNS 53, HTTPS 443, PC address %s)" % (info.get("lan_ip") or "?")
    if info.get("downloaded"):
        return "Host tool: stopped (ready: %s)" % (info.get("tool") or "downloaded")
    return "Host tool: not downloaded yet (Start host tool downloads it)"


def _ps5_line(state):
    cfg = state.get("config") or {}
    host = str(cfg.get("host") or "").strip()
    if not host:
        return "PS5: no address set (open Prospero Studio, then Settings)"
    services = (state.get("status") or {}).get("services") or []
    if not services:
        return "PS5 at %s: no answer from the services" % host
    on = [s.get("label") or s.get("id") for s in services if s.get("up")]
    if len(on) == len(services):
        return "PS5 at %s: all %d services on" % (host, len(on))
    return "PS5 at %s: %d of %d services on" % (host, len(on), len(services))


def run_gui():
    try:
        import tkinter as tk
    except Exception as exc:  # pragma: no cover - depends on the Python build
        print("Cannot open the launcher window: %s" % exc, file=sys.stderr)
        print("On Linux, install tkinter (for example: sudo apt install python3-tk).")
        print("Or start Prospero Studio without the launcher: python app.py")
        return 1

    app = AppProcess()
    root = tk.Tk()
    root.title("Prospero Studio Launcher")
    root.geometry("580x590")
    root.minsize(560, 580)
    root.configure(bg="#0d1226")

    bg = "#0d1226"
    card = "#161d3a"
    fg = "#e8ecf8"
    muted = "#93a0c4"
    accent = "#6d8bff"
    good = "#3ce0a0"
    bad = "#ff7185"

    def label(text, size=10, color=fg, bold=False):
        return tk.Label(root, text=text, font=("Segoe UI", size, "bold" if bold else "normal"),
                        bg=bg, fg=color, anchor="w", justify="left")

    title = label("Prospero Studio", 18, fg, True)
    title.pack(fill="x", padx=22, pady=(18, 0))
    label("PS5 homebrew manager for this PC", 10, muted).pack(fill="x", padx=22, pady=(0, 14))

    app_frame = tk.Frame(root, bg=card, highlightthickness=1, highlightbackground="#26305a")
    app_frame.pack(fill="x", padx=22, pady=(0, 10))
    app_state = tk.Label(app_frame, text="Checking...", font=("Segoe UI", 10, "bold"),
                         bg=card, fg=fg, anchor="w")
    app_state.pack(fill="x", padx=14, pady=(10, 2))
    app_url = tk.Label(app_frame, text=BASE + "/", font=("Consolas", 9), bg=card, fg=muted, anchor="w")
    app_url.pack(fill="x", padx=14, pady=(0, 2))
    ps5_state = tk.Label(app_frame, text="", font=("Segoe UI", 9), bg=card, fg=muted, anchor="w")
    ps5_state.pack(fill="x", padx=14, pady=(0, 10))

    host_frame = tk.Frame(root, bg=card, highlightthickness=1, highlightbackground="#26305a")
    host_frame.pack(fill="x", padx=22, pady=(0, 10))
    host_state = tk.Label(host_frame, text="", font=("Segoe UI", 10), bg=card, fg=fg, anchor="w")
    host_state.pack(fill="x", padx=14, pady=(10, 2))
    host_note = tk.Label(host_frame, text="Host tool serves the WebKit Autoloader page to your PS5 (User's Guide).",
                         font=("Segoe UI", 9), bg=card, fg=muted, anchor="w")
    host_note.pack(fill="x", padx=14, pady=(0, 10))

    buttons = tk.Frame(root, bg=bg)
    buttons.pack(fill="x", padx=22, pady=(2, 8))
    buttons.columnconfigure(0, weight=1)
    buttons.columnconfigure(1, weight=1)

    def mkbtn(text, row, col, cmd, color=accent, fgcolor="#ffffff"):
        btn = tk.Button(buttons, text=text, command=cmd, font=("Segoe UI", 10, "bold"),
                        bg=color, fg=fgcolor, activebackground=color, activeforeground=fgcolor,
                        relief="flat", bd=0, padx=12, pady=9, cursor="hand2")
        btn.grid(row=row, column=col, sticky="ew", padx=(0 if col == 0 else 6, 6 if col == 0 else 0), pady=5)
        return btn

    msg = tk.Label(root, text="", font=("Segoe UI", 9), bg=bg, fg=muted, anchor="w")
    msg.pack(fill="x", padx=22, pady=(2, 10))
    refresh = {"busy": False}

    def set_msg(text, color=muted):
        msg.configure(text=text, fg=color)

    def update_state():
        state = app_status()
        running = state["running"]
        app_state.configure(text="Prospero Studio: running" if running else "Prospero Studio: stopped",
                            fg=good if running else bad)
        if running:
            ps5_state.configure(text=_ps5_line(state))
            host_state.configure(text=_host_line(state.get("host")),
                                 fg=good if (state.get("host") or {}).get("running") else fg)
            start_btn.configure(state="disabled")
            host_start_btn.configure(state="disabled" if (state.get("host") or {}).get("running") else "normal")
            host_stop_btn.configure(state="normal" if (state.get("host") or {}).get("running") else "disabled")
            stop_btn.configure(state="normal")
            open_btn.configure(state="normal")
        else:
            ps5_state.configure(text="Not running. Press Start to open the app on this PC.")
            host_state.configure(text="Host tool: starts with Prospero Studio")
            start_btn.configure(state="normal")
            host_start_btn.configure(state="disabled")
            host_stop_btn.configure(state="disabled")
            stop_btn.configure(state="disabled")
            open_btn.configure(state="disabled")
        if running and (state.get("host") or {}).get("running"):
            host_note.configure(text="Running. Set the PS5 DNS to %s and open Settings > User's Guide." % (state["host"].get("lan_ip") or "this PC"))
        else:
            host_note.configure(text="Host tool serves the WebKit Autoloader page to your PS5 (User's Guide).")

    def tick():
        if not refresh["busy"]:
            update_state()
        root.after(2000, tick)

    def in_thread(work, done):
        def run():
            refresh["busy"] = True
            try:
                done(work())
            finally:
                refresh["busy"] = False
                update_state()
        threading.Thread(target=run, daemon=True).start()

    def on_start():
        set_msg("Starting Prospero Studio...")
        def work():
            return app.start()
        def done(ok):
            set_msg("Prospero Studio is running." if ok else "Could not start. Check data/launcher.log.", good if ok else bad)
        in_thread(work, done)

    def on_stop():
        set_msg("Stopping Prospero Studio...")
        def work():
            return app.stop()
        def done(ok):
            set_msg("Prospero Studio stopped." if ok else "The app did not stop in time.", good if ok else bad)
        in_thread(work, done)

    def on_open():
        webbrowser.open(BASE + "/")
        set_msg("Opened " + BASE + "/ in your browser.")

    def on_host(action):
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
                set_msg("Host tool started." if action == "start" else "Host tool stopped.", good)
            else:
                set_msg("Host tool: " + err, bad)
        in_thread(work, done)

    def on_close_all():
        set_msg("Stopping all related processes...")
        def work():
            return app.stop()
        def done(ok):
            if ok:
                set_msg("All stopped.")
                root.after(600, root.destroy)
            else:
                set_msg("Some processes did not stop. Check Task Manager.", bad)
        in_thread(work, done)

    start_btn = mkbtn("Start Prospero Studio", 0, 0, on_start, accent)
    stop_btn = mkbtn("Stop Prospero Studio", 0, 1, on_stop, "#2b355f")
    open_btn = mkbtn("Open in browser", 1, 0, on_open, "#1f9d74")
    host_start_btn = mkbtn("Start host tool", 2, 0, lambda: on_host("start"), "#3a4b9c")
    host_stop_btn = mkbtn("Stop host tool", 2, 1, lambda: on_host("stop"), "#3a4b9c")
    close_btn = mkbtn("Stop all and close", 3, 0, on_close_all, "#8f2f45")
    close_btn.grid_configure(columnspan=2)

    root.protocol("WM_DELETE_WINDOW", root.destroy)
    update_state()
    root.after(2000, tick)
    root.mainloop()
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Prospero Studio Launcher.")
    parser.add_argument("--status", action="store_true", help="Print the status as JSON and exit.")
    parser.add_argument("--stop", action="store_true", help="Stop the host tool and the app, then exit.")
    parser.add_argument("--start", action="store_true", help="Start the app, then exit.")
    parser.add_argument("--port", type=int, default=None,
                        help="Local port of the app server (default: 8765, or env PROSPERO_STUDIO_PORT).")
    args = parser.parse_args(argv)
    if args.port is not None:
        try:
            configure_port(args.port)
        except ValueError as exc:
            parser.error(str(exc))
    if args.status:
        print(json.dumps(app_status(), indent=2))
        return 0
    if args.stop:
        ok = AppProcess().stop()
        print("Stopped." if ok else "The app is still running.")
        return 0 if ok else 1
    if args.start:
        ok = AppProcess().start()
        print("Prospero Studio is running at %s" % BASE + "/" if ok else "Could not start. Check %s" % LOG_PATH)
        return 0 if ok else 1
    return run_gui()


if __name__ == "__main__":
    sys.exit(main())
