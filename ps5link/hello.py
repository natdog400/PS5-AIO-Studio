"""Send the small hello_world.elf sample to the PS5 ELF loader.

The setup checklist has a "Send hello payload" test button that calls `run_hello`.
The sample comes from the PS5 Payload SDK release (john-tornblom/ps5-payload-sdk
v0.9, `Payload.binaries.zip`, `samples/hello_world/hello_world.elf`). It prints one
line on the console and exits by itself. The app keeps no third-party payload in
the repo: the file is downloaded on first use into data/tools, and both the archive
and the ELF are checked by SHA-256 before they are used.
"""

import hashlib
import io
import os
import urllib.error
import urllib.request
import zipfile

from . import console, payloads, settings

HELLO_NAME = "hello_world.elf"
HELLO_URL = (
    "https://github.com/john-tornblom/ps5-payload-sdk/releases/download/releases/v0.9/"
    "Payload.binaries.zip"
)
HELLO_ZIP_SHA256 = "3d8f94916431fb5f7db7ea06c2daac7a660dde5cbd934a4bc64bb20e41dfd310"
HELLO_MEMBER = "samples/hello_world/hello_world.elf"
HELLO_SHA256 = "ddd8713ad64cf2fbd280ec7b781fb2fd32ad95fbe6ba9dc88686b9c951b409b4"
HELLO_SIZE = 72984
HELLO_MAX_BYTES = 2 * 1024 * 1024
HELLO_TIMEOUT = 30


class HelloError(Exception):
    pass


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _size_text(size):
    if size < 1024:
        return "%d B" % size
    return "%.1f KB" % (size / 1024.0)


def hello_path():
    """Local copy of the sample on this PC."""
    return os.path.join(settings.DATA_DIR, "tools", HELLO_NAME)


def read_hello_zip(raw):
    """Return the hello_world.elf bytes from the release zip bytes (both hashes checked)."""
    raw = bytes(raw or b"")
    if len(raw) > HELLO_MAX_BYTES:
        raise HelloError("The hello payload archive is larger than expected. It was not used.")
    if _sha256(raw) != HELLO_ZIP_SHA256:
        raise HelloError(
            "The hello payload archive from GitHub does not match the expected SHA-256. It was not used."
        )
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            data = archive.read(HELLO_MEMBER)
    except (zipfile.BadZipFile, KeyError) as exc:
        raise HelloError("The hello payload archive from GitHub could not be read: %s" % exc)
    if len(data) != HELLO_SIZE or _sha256(data) != HELLO_SHA256:
        raise HelloError(
            "%s from the archive does not match the expected SHA-256. It was not used." % HELLO_NAME
        )
    return data


def fetch_hello_zip():
    """Download the release archive bytes from GitHub."""
    request = urllib.request.Request(HELLO_URL, headers={"User-Agent": "PS5AIOStudio"})
    try:
        with urllib.request.urlopen(request, timeout=HELLO_TIMEOUT) as response:
            return response.read(HELLO_MAX_BYTES + 1)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise HelloError(
            "Cannot download %s from its GitHub release (%s). Check the internet connection on this PC, then try again."
            % (HELLO_NAME, getattr(exc, "reason", exc))
        )


def hello_bytes():
    """Return (data, downloaded) for the sample. A good kept copy in data/tools is used first."""
    try:
        with open(hello_path(), "rb") as f:
            kept = f.read(HELLO_MAX_BYTES + 1)
    except OSError:
        kept = b""
    if kept and len(kept) == HELLO_SIZE and _sha256(kept) == HELLO_SHA256:
        return kept, False
    data = read_hello_zip(fetch_hello_zip())
    path = hello_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        part = path + ".part"
        with open(part, "wb") as f:
            f.write(data)
        os.replace(part, path)
    except OSError:
        pass  # the sample can still be sent without the kept copy
    return data, True


def run_hello(cfg):
    """Send hello_world.elf to the ELF loader (port 9021). Raises HelloError on a problem."""
    host = str(cfg.get("host") or "").strip()
    if not host:
        raise HelloError("No PS5 address is set. Open Settings and enter the IP address of your PS5.")
    port = int(cfg.get("elf_port") or 9021)
    if not console.port_open(host, port):
        raise HelloError(
            "The ELF loader did not answer on port %s. Turn the ELF loader on in nexHEN (HEN page), then try again."
            % port
        )
    data, downloaded = hello_bytes()
    try:
        payloads.send(cfg, data)
    except payloads.PayloadError as exc:
        raise HelloError(str(exc)) from exc
    return {
        "ok": True,
        "name": HELLO_NAME,
        "size": len(data),
        "sha256": HELLO_SHA256,
        "downloaded": downloaded,
        "message": (
            "Sent %s (%s) to the ELF loader at %s:%s. The hello sample prints one line on the console and exits by itself."
            % (HELLO_NAME, _size_text(len(data)), host, port)
        ),
    }
