"""PS5 screenshots and video clips over FTP.

Captures live in /user/av_contents/photo and /user/av_contents/video as
<app>/<title id>/<xx>/<file> (paths from ps5-captures and Porkfolio).
"""

import posixpath
import re

from . import ftpclient, mediapreview

CAPTURE_ROOTS = (("photo", "/user/av_contents/photo"), ("video", "/user/av_contents/video"))
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
VIDEO_EXTS = tuple(mediapreview.VIDEO_TYPES)
SKIP_EXTS = (".meta", ".dat", ".ext")
TITLE_RE = re.compile(r"^[A-Z]{4}\d{5}$")
MAX_VISIT = 4000


class MediaError(Exception):
    pass


def _walk(client, root, kind, out, visited):
    stack = [(root, 0, "")]
    while stack:
        path, depth, rel = stack.pop()
        if depth > 6 or visited[0] > MAX_VISIT:
            continue
        try:
            entries = client.listdir(path)
        except ftpclient.FTPError:
            continue
        for entry in entries:
            visited[0] += 1
            if visited[0] > MAX_VISIT:
                break
            name = entry["name"]
            if entry["dir"]:
                if name.startswith("."):
                    continue
                stack.append((entry["path"], depth + 1, (rel + "/" + name).strip("/")))
                continue
            low = name.lower()
            if any(low.endswith(ext) for ext in SKIP_EXTS) or name.startswith("."):
                continue
            ext = posixpath.splitext(low)[1]
            title_id = ""
            for part in rel.split("/"):
                if TITLE_RE.match(part):
                    title_id = part
                    break
            out.append({
                "name": name,
                "path": entry["path"],
                "kind": kind,
                "size": int(entry.get("size") or 0),
                "modified": entry.get("modified") or "",
                "folder": rel,
                "ext": ext,
                "titleId": title_id,
                "previewable": ext in IMAGE_EXTS,
                "playable": ext in VIDEO_EXTS,
                "hdr": ext in mediapreview.JXR_EXTS,
            })


def list_captures(cfg, kind="all", limit=600):
    kind = str(kind or "all").strip().lower()
    if kind not in ("all", "photo", "video"):
        kind = "all"
    found = []
    visited = [0]
    try:
        with ftpclient.PS5FTP(cfg) as client:
            for root_kind, root in CAPTURE_ROOTS:
                if kind != "all" and kind != root_kind:
                    continue
                _walk(client, root, root_kind, found, visited)
    except ftpclient.FTPError as exc:
        raise MediaError(str(exc)) from exc
    found.sort(key=lambda item: (item["modified"], item["name"]), reverse=True)
    total = len(found)
    return {
        "items": found[:limit],
        "total": total,
        "truncated": total > limit,
        "counts": {
            "photo": sum(1 for item in found if item["kind"] == "photo"),
            "video": sum(1 for item in found if item["kind"] == "video"),
        },
    }


def delete_capture(cfg, path):
    target = ftpclient.norm(path)
    if not any(target.startswith(root.rstrip("/") + "/") for _kind, root in CAPTURE_ROOTS):
        raise MediaError("Only screenshots and video clips in /user/av_contents can be deleted here.")
    if target.endswith("/"):
        raise MediaError("Pick a capture file.")
    with ftpclient.PS5FTP(cfg) as client:
        client.delete(target, is_dir=False)
    return True
