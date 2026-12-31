"""PS5 leftover cleanup API handlers (v1.19)."""

from ps5link import ps5clean, settings
from ps5link.webutil import ApiError


class CleanMixin:
    def api_cleanup_preview(self):
        return self.send_json(200, ps5clean.preview(settings.load()))

    def api_cleanup_start(self):
        body = self.read_json()
        paths = body.get("paths")
        if not isinstance(paths, list):
            paths = []
        try:
            result = ps5clean.start(settings.load(), paths, confirm=bool(body.get("confirm")))
        except ps5clean.CleanError as exc:
            raise ApiError(400, str(exc))
        return self.send_json(200, result)

    def api_cleanup_job(self):
        return self.send_json(200, {"ok": True, "job": ps5clean.status()})
