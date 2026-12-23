"""Check guide links from this PC with a small HTTP request. Read-only."""

import concurrent.futures
import http.client
import ssl
import time
import urllib.error
import urllib.request

from . import __version__

USER_AGENT = "ProsperoStudio/" + __version__
TIMEOUT = 8
BLOCKED_CODES = (401, 403, 429)
MAX_URLS = 200


def check_url(url, timeout=TIMEOUT):
    """Return {url, state, status, error}; state is ok, blocked or broken."""
    url = str(url or "").strip()
    if not (url.startswith("https://") or url.startswith("http://")):
        return {"url": url, "state": "broken", "status": 0, "error": "Not an http(s) link."}
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
            "Range": "bytes=0-1023",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            code = int(getattr(res, "status", 0) or res.getcode() or 0)
        if 200 <= code < 400:
            return {"url": url, "state": "ok", "status": code, "error": ""}
        if code in BLOCKED_CODES:
            return {"url": url, "state": "blocked", "status": code, "error": "The site refused the check (HTTP %d)." % code}
        return {"url": url, "state": "broken", "status": code, "error": "HTTP %d." % code}
    except urllib.error.HTTPError as exc:
        code = int(exc.code or 0)
        try:
            exc.close()
        except Exception:
            pass
        if code in BLOCKED_CODES:
            return {"url": url, "state": "blocked", "status": code, "error": "The site refused the check (HTTP %d)." % code}
        return {"url": url, "state": "broken", "status": code, "error": "HTTP %d." % code}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        reason_obj = getattr(exc, "reason", exc)
        reason = str(reason_obj)[:200]
        if isinstance(reason_obj, ssl.SSLError) or "CERTIFICATE_VERIFY_FAILED" in reason:
            return {
                "url": url, "state": "blocked", "status": 0,
                "error": "The PC could not verify this site's certificate. The link may still work in a browser.",
            }
        if isinstance(exc, http.client.HTTPException):
            return {
                "url": url, "state": "broken", "status": 0,
                "error": "The site sent an answer the check could not read.",
            }
        return {"url": url, "state": "broken", "status": 0, "error": reason or "No answer."}
    except Exception as exc:
        return {"url": url, "state": "broken", "status": 0, "error": str(exc)[:200] or "The check failed."}


def _safe_check(url, timeout=TIMEOUT):
    """Run check_url, so one bad link never stops the rest of the list."""
    try:
        return check_url(url, timeout=timeout)
    except Exception as exc:
        return {"url": url, "state": "broken", "status": 0, "error": str(exc)[:200] or "The check failed."}


def check_urls(urls, workers=8, timeout=TIMEOUT):
    """Check a list of links, remove duplicates and count each state."""
    unique = []
    seen = set()
    for raw in urls or []:
        url = str(raw or "").strip()
        if url and url not in seen:
            seen.add(url)
            unique.append(url)
        if len(unique) >= MAX_URLS:
            break
    results = {}
    counts = {"ok": 0, "blocked": 0, "broken": 0}
    if unique:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(max(1, workers), len(unique))) as pool:
            for result in pool.map(lambda item: _safe_check(item, timeout=timeout), unique):
                results[result["url"]] = result
                counts[result["state"]] = counts.get(result["state"], 0) + 1
    return {
        "ok": True, "results": results, "checked": len(unique), "counts": counts,
        "time": time.strftime("%Y-%m-%d %H:%M"),
    }
