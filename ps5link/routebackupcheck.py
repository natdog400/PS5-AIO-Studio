"""Backup check API handlers (GET /api/backups/verify, POST /api/backups/verify/start)."""

from ps5link import backupcheck

from ps5link.webutil import ApiError


class BackupCheckMixin:
    def api_backupcheck_job(self):
        return self.send_json(200, backupcheck.status())

    def api_backupcheck_start(self):
        body = self.read_json()
        kind = str(body.get("kind") or "all").strip().lower() or "all"
        deep = bool(body.get("deep"))
        try:
            out = backupcheck.start(kind, deep)
        except backupcheck.BackupCheckError as exc:
            message = str(exc)
            code = 409 if "already running" in message else 400
            raise ApiError(code, message)
        return self.send_json(200, out)
