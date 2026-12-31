"""One-file redacted bug report for PS5-AIO-Studio.

The report holds the app version, a short settings summary (no host, password,
token or console names), the shell watch summary, the end of the newest watch
log file and problem lines from the newest kernel log. Every IP address, MAC,
email, serial-like ID, user profile path and long hex token is replaced before
the text is returned. Nothing is sent anywhere; the user downloads the file.
"""

import glob
import os
import platform
import re
import struct
import time

from ps5link import __version__, settings, shellwatch

MAX_TEXT = 200 * 1024
WATCH_TAIL_LINES = 20
KLOG_TAIL_LINES = 30
KLOG_HIT_LINES = 20

SAFE_BOOLS = (
    "keep_app_backup", "auto_update_apps", "auto_update_app", "check_updates_startup",
    "store_betas", "autoload_package", "shellwatch_auto_restart",
)
SAFE_PORTS = (
    ("ftp_port", "FTP port"), ("elf_port", "ELF loader port"), ("pkg_port", "PKG installer port"),
    ("sh_port", "Shell server port"), ("klog_port", "Kernel log port"),
)

# Bounded local part: long word runs in logs must not cause slow backtracking.
EMAIL_RE = re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63})+")
IPV4_RE = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
MAC_RE = re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")
IPV6_CANDIDATE_RE = re.compile(r"(?<![0-9A-Za-z:])([0-9A-Fa-f:]{2,45})(?![0-9A-Za-z:])")
WIN_USER_RE = re.compile(r"([A-Za-z]:[\\/]+Users[\\/]+)([^\\/\s:\"']+)")
UNIX_USER_RE = re.compile(r"(/(?:home|Users)/)([^/\s:\"']+)")
PS5_USER_RE = re.compile(r"(/user/home/)([^/\s:\"']+)")
SERIAL_LABEL_RE = re.compile(
    r"(?i)\b(serial(?:\s*(?:number|no\.?|#))?|ps5\s*serial|ps5\s*id|user[ _-]?id|account[ _-]?id)"
    r"(\s*[:=]\s*)([^\s,;]+)")
# One token pass: serial-like IDs, long hex, long mixed IDs and long numbers.
ALNUM_TOKEN_RE = re.compile(r"\b[A-Za-z0-9]{10,}\b")
UNDERSCORE_TOKEN_RE = re.compile(r"\b[A-Za-z0-9]+(?:_[A-Za-z0-9]+)+\b")
HEX_CHARS_RE = re.compile(r"[0-9a-fA-F]+")


def _redact_joined_token(match):
    tok = match.group(0)
    if len(tok) < 16:
        return tok
    if not any(ch.isdigit() for ch in tok) or not any(ch.isalpha() for ch in tok):
        return tok
    return "<ID>"


def _redact_token(match):
    tok = match.group(0)
    digits = sum(1 for ch in tok if ch.isdigit())
    letters = len(tok) - digits
    if digits == 0:
        return tok
    if tok.isdigit():
        return "<NUM>" if len(tok) >= 12 else tok
    # Keep SHA-256 digests (64 hex chars).
    if len(tok) == 64 and HEX_CHARS_RE.fullmatch(tok) and re.search(r"[a-fA-F]", tok):
        return tok
    # All-capital token with several digits and a letter: PS5 serial-like.
    if tok.isupper() and digits >= 4 and letters >= 1 and len(tok) >= 10:
        return "<REDACTED>"
    if 12 <= len(tok) <= 63 and HEX_CHARS_RE.fullmatch(tok) and re.search(r"[a-fA-F]", tok):
        return "<HEX>"
    if len(tok) >= 16 and letters >= 1:
        return "<ID>"
    return tok


def _is_ipv6_candidate(match):
    token = match.group(1)
    if token.count(":") < 2:
        return token
    if not re.fullmatch(r"[0-9A-Fa-f:]+", token):
        return token
    if "::" not in token:
        parts = token.split(":")
        if len(parts) == 3 and all(len(p) == 2 and p.isdigit() for p in parts):
            return token  # HH:MM:SS time
        if token.count(":") < 3 and not re.search(r"[a-fA-F]", token):
            return token
    return "<IP>"


def redact(text):
    """Remove personal information from one text block."""
    out = str(text or "")
    out = EMAIL_RE.sub("<EMAIL>", out)
    out = MAC_RE.sub("<MAC>", out)
    out = IPV4_RE.sub("<IP>", out)
    out = IPV6_CANDIDATE_RE.sub(_is_ipv6_candidate, out)
    out = SERIAL_LABEL_RE.sub(lambda m: "%s%s<REDACTED>" % (m.group(1), m.group(2)), out)
    out = WIN_USER_RE.sub(lambda m: m.group(1) + "<USER>", out)
    out = UNIX_USER_RE.sub(lambda m: m.group(1) + "<USER>", out)
    out = PS5_USER_RE.sub(lambda m: m.group(1) + "<USER>", out)
    out = ALNUM_TOKEN_RE.sub(_redact_token, out)
    out = UNDERSCORE_TOKEN_RE.sub(_redact_joined_token, out)
    # Self-check: no IPv4 or email may survive redaction.
    for _ in range(3):
        again = IPV4_RE.sub("<REDACTED>", EMAIL_RE.sub("<REDACTED>", out))
        if again == out:
            break
        out = again
    return out


def _logs_dir():
    return os.path.join(settings.DATA_DIR, "logs")


WATCH_NAME_RE = re.compile(r"^shell-watch-\d{8}-\d{6}\.jsonl$")


def _newest(pattern):
    files = sorted(glob.glob(os.path.join(_logs_dir(), pattern)))
    files = [f for f in files if os.path.isfile(f)]
    return files[-1] if files else ""


def _newest_watch():
    """Newest sample log file (leak-test files are skipped)."""
    files = sorted(glob.glob(os.path.join(_logs_dir(), shellwatch.LOG_PREFIX + "*.jsonl")))
    files = [f for f in files if os.path.isfile(f) and WATCH_NAME_RE.match(os.path.basename(f))]
    if files:
        return files[-1]
    return _newest(shellwatch.LOG_PREFIX + "*.jsonl")


def _tail_lines(path, count):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    return lines[-count:]


def _klog_problem_lines(path):
    is_hit = getattr(shellwatch, "_is_klog_hit", None)
    strong = tuple(getattr(shellwatch, "KLOG_STRONG", ()))
    bad = tuple(getattr(shellwatch, "KLOG_BAD", ()))
    out = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.rstrip("\r\n")
                if not line:
                    continue
                low = line.lower()
                hit = False
                if callable(is_hit):
                    try:
                        hit = bool(is_hit(line))
                    except Exception:
                        hit = False
                if not hit:
                    hit = any(w in low for w in strong) or ("shsrv" in low and any(w in low for w in bad))
                if hit:
                    out.append(line)
    except OSError:
        return []
    return out[-KLOG_TAIL_LINES:]


def _settings_lines():
    cfg = {}
    try:
        cfg = settings.load()
    except Exception:
        cfg = {}
    lines = ["Settings (non-secret values only):"]
    for key in SAFE_BOOLS:
        lines.append("  %s: %s" % (key, bool(cfg.get(key))))
    for key, label in SAFE_PORTS:
        lines.append("  %s: %s" % (label, cfg.get(key, "")))
    lines.append("  PS5 address set: %s" % ("yes" if str(cfg.get("host") or "").strip() else "no"))
    consoles = cfg.get("consoles") if isinstance(cfg.get("consoles"), list) else []
    lines.append("  console profiles: %d (names hidden)" % len(consoles))
    lines.append("  FTP user set: %s" % ("yes" if str(cfg.get("ftp_user") or "") not in ("", "anonymous") else "no"))
    lines.append("  GitHub token set: %s" % ("yes" if str(cfg.get("github_token") or "").strip() else "no"))
    return lines


def _watch_lines():
    lines = ["Shell watch:"]
    try:
        st = shellwatch.status()
    except Exception as exc:
        lines.append("  status error: %s" % (str(exc) or exc.__class__.__name__))
        st = {}
    job = st.get("job") if isinstance(st, dict) else {}
    if isinstance(job, dict):
        for key in ("active", "interval", "samples", "errors", "startedText", "file",
                    "message", "error", "autoRestart", "alertCount", "restarts", "lastRestart"):
            if key in job:
                val = job.get(key)
                if isinstance(val, (dict, list)):
                    val = str(val)[:300]
                lines.append("  %s: %s" % (key, val))
        last = job.get("last")
        if isinstance(last, dict):
            bits = []
            for key in ("time", "ok", "ms", "error", "processes", "shCount", "shsrvCount"):
                if key in last:
                    bits.append("%s=%s" % (key, last.get(key)))
            lines.append("  last sample: %s" % " ".join(bits))
    summary = st.get("summary") if isinstance(st, dict) else None
    if isinstance(summary, dict):
        lines.append("  summary:")
        for key in ("samples", "ok", "errors", "leaks", "alerts", "restarts",
                    "firstTime", "lastTime", "shGrew", "shsrvChanged", "klogHits", "klogKeywords", "verdict"):
            if key in summary:
                lines.append("    %s: %s" % (key, summary.get(key)))
    return lines


def _newest_watch_tail():
    path = _newest_watch()
    if not path:
        return [], []
    lines = _tail_lines(path, WATCH_TAIL_LINES)
    hits = []
    for line in lines:
        low = line.lower()
        if '"klog": [' in low and '"klog": []' not in low:
            hits.append(line)
    return lines, hits[-KLOG_HIT_LINES:]


def _klog_path_line():
    path = _newest("klog-*.txt")
    if not path:
        return []
    return _klog_problem_lines(path)


def _fit(text, limit=MAX_TEXT):
    data = text.encode("utf-8")
    if len(data) <= limit:
        return text, len(data)
    cut = data[:limit].decode("utf-8", "ignore")
    cut += "\n[report cut at %d KB]\n" % (limit // 1024)
    return cut, len(cut.encode("utf-8"))


def build():
    """Build the redacted report. Returns {ok, filename, generated, text, bytes}."""
    now = time.time()
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    generated = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
    bits = 64 if struct.calcsize("P") == 8 else 32
    lines = [
        "PS5-AIO-Studio bug report",
        "Generated: %s" % generated,
        "App version: %s" % __version__,
        "OS: %s %s (%s, %d-bit)" % (platform.system(), platform.release(), platform.machine(), bits),
        "Python: %s" % platform.python_version(),
        "",
    ]
    lines.extend(_settings_lines())
    lines.append("")
    lines.extend(_watch_lines())
    lines.append("")
    watch_tail, klog_hits = _newest_watch_tail()
    watch_file = os.path.basename(_newest_watch() or "")
    lines.append("Newest watch log tail (%s, last %d lines):" % (watch_file or "none", WATCH_TAIL_LINES))
    lines.extend(watch_tail or ["  (no watch log found)"])
    lines.append("")
    klog_file = os.path.basename(_newest("klog-*.txt") or "")
    klog_lines = _klog_path_line()
    lines.append("Kernel log problem lines (%s, last %d lines):" % (klog_file or "none", KLOG_TAIL_LINES))
    lines.extend(klog_lines or ["  (no problem lines found)"])
    lines.append("")
    lines.append("Recent kernel log hits from the watch log (%d):" % len(klog_hits))
    lines.extend(klog_hits or ["  (none)"])
    lines.append("")
    text = redact("\n".join(lines))
    text, size = _fit(text)
    return {
        "ok": True,
        "filename": "ps5-aio-studio-bugreport-%s.txt" % stamp,
        "generated": generated,
        "text": text,
        "bytes": size,
    }
