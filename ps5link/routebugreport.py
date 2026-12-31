"""Bug report API handlers (v1.19)."""

from ps5link import bugreport


class BugReportMixin:
    def api_bugreport(self):
        """GET /api/bugreport - build the redacted report and return it as JSON."""
        try:
            res = bugreport.build()
        except Exception as exc:
            from ps5link.webutil import ApiError
            raise ApiError(500, "Could not build the bug report: %s" % (str(exc) or exc.__class__.__name__))
        return self.send_json(200, res)

    def api_bugreport_download(self):
        """GET /api/bugreport.txt - same report as a plain-text download."""
        try:
            res = bugreport.build()
        except Exception as exc:
            from ps5link.webutil import ApiError
            raise ApiError(500, "Could not build the bug report: %s" % (str(exc) or exc.__class__.__name__))
        data = res["text"].encode("utf-8")
        name = res["filename"]
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Disposition", 'attachment; filename="%s"' % name)
        self.end_headers()
        self.write_raw(data)
