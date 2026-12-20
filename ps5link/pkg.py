"""Talk to nexHEN's package installer (HTTP on port 9090).

Protocol, taken from nexHEN's source (source/daemon/source/pkg_server.cpp):

  GET  /state
       Answers {"deleteAfter": bool, "items": [ {id, label, target, state,
       sent, size, pct, msg}, ... ]}.

  POST /upload?name=<file>.pkg
       The request body is the package file (Content-Length is required).
       nexHEN writes it to its pkgs folder on the console, adds a queue item
       with state "uploading", then installs it. The answer comes when the
       upload has ended and holds the queue JSON (or HTTP 400 with an error).

  POST /cancel?id=<id>        Cancel a queue item.
  POST /pause?id=<id>         Pause a waiting item (or ask an install to pause).
  POST /resume?id=<id>        Resume a paused item.
  POST /retry?id=<id>         Queue a finished item again.
  POST /remove?id=<id>        Remove an item from the queue.
  POST /clear                 Remove finished items from the queue.
  POST /toggle-delete         Switch "delete .pkg after install" on/off.
  POST /add                   Body: an absolute .pkg path on the PS5 or an
                              http(s) link. nexHEN queues it without an upload.

nexHEN rejects a request whose Origin header is not its own page, so the
client sends no Origin header. Queue item states: uploading, waiting,
paused, installing, done, error.
"""

import http.client
import json
import socket
import urllib.parse


class PkgError(Exception):
    pass


def _addr(cfg):
    host = str(cfg.get("host") or "").strip()
    if not host:
        raise PkgError("No PS5 address is set. Open Settings and enter the IP address of your PS5.")
    return host, int(cfg.get("pkg_port") or 9090)


def _unreachable(host, port, exc):
    return PkgError(
        "Cannot reach nexHEN's package installer at %s:%s. Check that the PS5 is on and that "
        "nexHEN is loaded. [%s]" % (host, port, exc)
    )


def _error_text(status, body):
    text = body.decode("utf-8", "replace").strip() if isinstance(body, (bytes, bytearray)) else str(body or "")
    try:
        data = json.loads(text)
        if isinstance(data, dict) and data.get("error"):
            return str(data["error"])
    except ValueError:
        pass
    return "The PS5 installer answered HTTP %s%s" % (status, (": " + text) if text else ".")


def _check_state(data, host, port):
    if not isinstance(data, dict) or "deleteAfter" not in data or not isinstance(data.get("items"), list):
        raise PkgError(
            "The service at %s:%s is not nexHEN's package installer." % (host, port)
        )
    return data


def get_state(cfg, timeout=3.0):
    """Return nexHEN's installer queue as a dict. Raises PkgError."""
    host, port = _addr(cfg)
    try:
        conn = http.client.HTTPConnection(host, port, timeout=timeout)
        try:
            conn.request("GET", "/state")
            res = conn.getresponse()
            body = res.read()
        finally:
            conn.close()
    except (OSError, http.client.HTTPException) as exc:
        raise _unreachable(host, port, exc) from exc
    if res.status != 200:
        raise PkgError(
            "The service at %s:%s is not nexHEN's package installer (HTTP %s)." % (host, port, res.status)
        )
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise PkgError(
            "The service at %s:%s is not nexHEN's package installer." % (host, port)
        ) from exc
    return _check_state(data, host, port)


def _post_small(host, port, path, timeout=4.0, body=b"", content_type=None):
    headers = {"Content-Type": content_type} if content_type else {}
    try:
        conn = http.client.HTTPConnection(host, port, timeout=timeout)
        try:
            conn.request("POST", path, body=body, headers=headers)
            res = conn.getresponse()
            raw = res.read()
        finally:
            conn.close()
    except (OSError, http.client.HTTPException) as exc:
        raise _unreachable(host, port, exc) from exc
    return res.status, raw


def _parse_state(body):
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None

ACTIONS = ("cancel", "pause", "resume", "retry", "remove")


def action(cfg, act, item_id):
    """Run one queue action (cancel, pause, resume, retry, remove) on a queue item."""
    if act not in ACTIONS:
        raise PkgError("Unknown installer action.")
    try:
        item_id = int(item_id)
    except (TypeError, ValueError):
        raise PkgError("Queue item id is missing.")
    if item_id <= 0:
        raise PkgError("Queue item id is missing.")
    host, port = _addr(cfg)
    status, body = _post_small(host, port, "/%s?id=%d" % (act, item_id))
    if not 200 <= status < 300:
        raise PkgError(_error_text(status, body))
    return _parse_state(body)


def clear(cfg):
    host, port = _addr(cfg)
    status, body = _post_small(host, port, "/clear")
    if not 200 <= status < 300:
        raise PkgError(_error_text(status, body))
    return _parse_state(body)


def toggle_delete(cfg):
    """Switch nexHEN's "delete the .pkg after install" setting. Returns the queue state."""
    host, port = _addr(cfg)
    status, body = _post_small(host, port, "/toggle-delete")
    if not 200 <= status < 300:
        raise PkgError(_error_text(status, body))
    data = _parse_state(body)
    if data is None:
        raise PkgError("The PS5 installer sent an unexpected answer.")
    return data


def add(cfg, target):
    """Queue an install without an upload: POST /add with a link or a PS5 .pkg path."""
    target = str(target or "").strip()
    low = target.lower()
    if low.startswith("http://") or low.startswith("https://"):
        if len(target) <= 8 or any(ch.isspace() for ch in target) or any(ord(ch) < 32 for ch in target):
            raise PkgError("That link is not valid. Use a link with no spaces.")
    elif target.startswith("/"):
        if len(target) <= 5 or not low.endswith(".pkg") or any(ord(ch) < 32 for ch in target):
            raise PkgError("A console path must end in .pkg, like /data/nexHEN/pkgs/game.pkg.")
    else:
        raise PkgError("Enter an http(s) link or an absolute .pkg path on the PS5.")
    host, port = _addr(cfg)
    status, body = _post_small(
        host, port, "/add", timeout=8.0, body=target.encode("utf-8"), content_type="text/plain; charset=utf-8"
    )
    if not 200 <= status < 300:
        raise PkgError(_error_text(status, body))
    return _parse_state(body)


def upload(cfg, name, length, chunks, timeout=120.0):
    """Send a .pkg to nexHEN: POST /upload?name=<name> with the file as the body.

    `chunks` is an iterable of bytes with a total size of `length`.
    Returns the queue JSON that nexHEN sends back, or None.
    """
    host, port = _addr(cfg)
    length = int(length)
    path = "/upload?" + urllib.parse.urlencode({"name": name})
    try:
        sock = socket.create_connection((host, port), timeout=10)
    except OSError as exc:
        raise _unreachable(host, port, exc) from exc
    reply = bytearray()
    try:
        head = (
            "POST %s HTTP/1.1\r\n"
            "Host: %s:%d\r\n"
            "Content-Type: application/octet-stream\r\n"
            "Content-Length: %d\r\n"
            "Connection: close\r\n"
            "\r\n" % (path, host, port, length)
        ).encode("ascii")
        sent = 0
        try:
            sock.sendall(head)
            for chunk in chunks:
                if not chunk:
                    continue
                sock.sendall(chunk)
                sent += len(chunk)
            if sent != length:
                raise PkgError("The package upload was cut short (%d of %d bytes)." % (sent, length))
            sock.settimeout(timeout)
            while True:
                buf = sock.recv(65536)
                if not buf:
                    break
                reply.extend(buf)
                if len(reply) > 8 * 1024 * 1024:
                    break
        except socket.timeout as exc:
            raise PkgError("The PS5 installer did not answer in time. [%s]" % exc) from exc
        except OSError as exc:
            raise PkgError("The upload to the PS5 failed: %s" % exc) from exc
    finally:
        try:
            sock.close()
        except OSError:
            pass

    raw = bytes(reply)
    if not raw:
        raise PkgError("The PS5 installer closed the connection without an answer.")
    sep = raw.find(b"\r\n\r\n")
    if sep < 0:
        raise PkgError("The PS5 installer sent an unexpected answer.")
    head_lines = raw[:sep].decode("latin-1", "replace").split("\r\n")
    parts = head_lines[0].split(" ", 2)
    try:
        status = int(parts[1])
    except (IndexError, ValueError) as exc:
        raise PkgError("The PS5 installer sent an unexpected answer.") from exc
    body = raw[sep + 4:]
    if status != 200:
        raise PkgError(_error_text(status, body))
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None
