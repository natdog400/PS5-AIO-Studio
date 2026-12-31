"""Read-only storage overview API handler."""

from ps5link import settings, storage
from ps5link.webutil import ApiError


class StorageMixin:
    def api_storage_overview(self, query):
        refresh = str((query or {}).get("refresh", ["0"])[0] or "") == "1"
        try:
            data = storage.overview(settings.load(), refresh=refresh)
        except storage.StorageError as exc:
            raise ApiError(400, str(exc))
        return self.send_json(200, data)
