"""Full backup wizard API handlers."""

from ps5link import backupall, settings
from ps5link.webutil import ApiError


class BackupAllMixin:
    def api_backup_all_start(self):
        cfg = settings.load()
        if not str(cfg.get("host") or "").strip():
            raise ApiError(400, backupall.NO_HOST_MESSAGE)
        try:
            return self.send_json(200, backupall.start(cfg))
        except backupall.BackupAllError as exc:
            message = str(exc) or "The full backup cannot start."
            raise ApiError(409 if message == backupall.LOCK_MESSAGE else 400, message)

    def api_backup_all_job(self):
        return self.send_json(200, {"ok": True, "job": backupall.status()})

    def api_backup_all_cancel(self):
        stopped = backupall.cancel()
        return self.send_json(200, {
            "ok": True, "job": backupall.status(),
            "message": "Stopping the full backup..." if stopped else "No full backup is running.",
        })
