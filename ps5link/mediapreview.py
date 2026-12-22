"""Browser previews for PS5 captures: HDR screenshots (.jxr) and video clips.

HDR screenshots are JPEG XR (.jxr), which browsers cannot show. Windows has a
JPEG XR decoder built in (Windows Imaging Component), so PowerShell converts
a .jxr file to a small JPEG on this PC. Video clips are copied once to the
PC cache, then the browser plays them from the cache with range requests.

Every preview is cached in data/cache/media by PS5 path, size and date, so
the list loads fast the second time and a replaced file is converted again.
"""

import hashlib
import os
import shutil
import subprocess
import tempfile
import threading
import uuid

from . import settings

JXR_EXTS = (".jxr", ".wdp", ".hdp")
VIDEO_TYPES = {
    ".webm": "video/webm",
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
}
PREVIEW_MAX_PX = 1280
CACHE_SUBDIR = "media"
CACHE_MAX_BYTES = 2 * 1024 * 1024 * 1024
CONVERT_TIMEOUT = 90

_lock = threading.Lock()

_PS1 = r"""param([string]$In, [string]$Out, [int]$Max = 1280)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationCore
$fs = [System.IO.File]::OpenRead($In)
try {
    $dec = [System.Windows.Media.Imaging.BitmapDecoder]::Create($fs, [System.Windows.Media.Imaging.BitmapCreateOptions]::PreservePixelFormat, [System.Windows.Media.Imaging.BitmapCacheOption]::OnLoad)
    $frame = $dec.Frames[0]
    $w = $frame.PixelWidth; $h = $frame.PixelHeight
    $scale = 1.0
    if ($Max -gt 0 -and ($w -gt $Max -or $h -gt $Max)) { $scale = [Math]::Min($Max / $w, $Max / $h) }
    $conv = New-Object System.Windows.Media.Imaging.FormatConvertedBitmap($frame, [System.Windows.Media.PixelFormats]::Bgr24, $null, 0)
    if ($scale -lt 1.0) {
        $tf = New-Object System.Windows.Media.Imaging.TransformedBitmap($conv, (New-Object System.Windows.Media.ScaleTransform($scale, $scale)))
    } else {
        $tf = $conv
    }
    $enc = New-Object System.Windows.Media.Imaging.JpegBitmapEncoder
    $enc.QualityLevel = 88
    $enc.Frames.Add([System.Windows.Media.Imaging.BitmapFrame]::Create($tf))
    $outStream = [System.IO.File]::Create($Out)
    try { $enc.Save($outStream) } finally { $outStream.Close() }
} finally {
    $fs.Close()
}
"""


def _powershell():
    if os.name != "nt":
        return None
    return shutil.which("powershell.exe") or shutil.which("powershell")


def jxr_available():
    """True when this PC can convert HDR screenshots (.jxr) to JPEG."""
    return _powershell() is not None


def cache_dir():
    path = os.path.join(settings.CACHE_DIR, CACHE_SUBDIR)
    os.makedirs(path, exist_ok=True)
    return path


def _key(remote, size, modified, tag):
    raw = "%s|%s|%s|%s" % (remote, int(size or 0), modified or "", tag)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _script_path():
    path = os.path.join(cache_dir(), "_wic_jxr.ps1")
    if not os.path.isfile(path):
        tmp = path + ".%s.tmp" % uuid.uuid4().hex
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(_PS1)
        os.replace(tmp, path)
    return path


def prune_cache():
    """Keep the media cache below CACHE_MAX_BYTES by removing the oldest files."""
    folder = cache_dir()
    files = []
    total = 0
    try:
        for name in os.listdir(folder):
            if name.startswith("_"):
                continue
            path = os.path.join(folder, name)
            if not os.path.isfile(path):
                continue
            st = os.stat(path)
            files.append((st.st_mtime, st.st_size, path))
            total += st.st_size
    except OSError:
        return
    if total <= CACHE_MAX_BYTES:
        return
    files.sort()
    for _mtime, size, path in files:
        try:
            os.remove(path)
            total -= size
        except OSError:
            continue
        if total <= CACHE_MAX_BYTES:
            break


def preview_jpeg(remote, size, modified, fetch, max_px=PREVIEW_MAX_PX):
    """Return the path of a JPEG copy of a .jxr file on this PC, or None.

    `fetch(local_path)` downloads the remote file to a local path.
    """
    if not jxr_available():
        return None
    dst = os.path.join(cache_dir(), _key(remote, size, modified, "jpg%d" % max_px) + ".jpg")
    if os.path.isfile(dst) and os.path.getsize(dst) > 0:
        return dst
    with _lock:
        if os.path.isfile(dst) and os.path.getsize(dst) > 0:
            return dst
        work = tempfile.mkdtemp(dir=settings.TMP_DIR, prefix="jxr_")
        src = os.path.join(work, "in.jxr")
        out = os.path.join(work, "out.jpg")
        try:
            fetch(src)
            if not os.path.isfile(src) or os.path.getsize(src) <= 0:
                return None
            script = _script_path()
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(
                [
                    _powershell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-File", script, "-In", src, "-Out", out, "-Max", str(int(max_px)),
                ],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=CONVERT_TIMEOUT, creationflags=flags,
            )
            if proc.returncode != 0 or not os.path.isfile(out) or os.path.getsize(out) <= 0:
                return None
            tmp_dst = dst + ".%s.tmp" % uuid.uuid4().hex
            shutil.copyfile(out, tmp_dst)
            os.replace(tmp_dst, dst)
            prune_cache()
            return dst
        except (OSError, subprocess.SubprocessError):
            return None
        finally:
            shutil.rmtree(work, ignore_errors=True)


def video_path(remote, size, modified, ext, fetch):
    """Copy a video clip to the PC cache once and return its local path.

    `fetch(local_path)` downloads the remote file to a local path.
    """
    ext = str(ext or "").lower()
    if ext not in VIDEO_TYPES:
        raise ValueError("Unsupported video type: %s" % ext)
    dst = os.path.join(cache_dir(), _key(remote, size, modified, "video") + ext)
    if os.path.isfile(dst) and os.path.getsize(dst) > 0:
        return dst
    with _lock:
        if os.path.isfile(dst) and os.path.getsize(dst) > 0:
            return dst
        tmp = dst + ".%s.part" % uuid.uuid4().hex
        try:
            fetch(tmp)
            if not os.path.isfile(tmp) or os.path.getsize(tmp) <= 0:
                raise OSError("The clip is empty or could not be copied.")
            os.replace(tmp, dst)
            prune_cache()
            return dst
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
