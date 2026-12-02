"""Small single-process abuse limiter for sensitive Flask endpoints.

For multi-worker or multi-host deployments, enforce equivalent or stricter
limits at the trusted reverse proxy/API gateway. This limiter intentionally
uses request.remote_addr only; do not trust arbitrary forwarded headers.
"""

from hashlib import sha256
from threading import Lock
from time import monotonic
from io import BytesIO
from zipfile import BadZipFile, ZipFile
import json
import pytest


class FixedWindowLimiter:
    def __init__(self, limit=5, window_seconds=900, max_keys=10000):
        self.limit = int(limit)
        self.window_seconds = int(window_seconds)
        self.max_keys = int(max_keys)

        if self.limit < 1:
            raise ValueError("limit must be at least 1")
        if self.window_seconds < 1:
            raise ValueError("window_seconds must be at least 1")
        if self.max_keys < 1:
            raise ValueError("max_keys must be at least 1")

        self._entries = {}
        self._lock = Lock()

    @staticmethod
    def _key(scope, address, identity):
        raw = f"{scope}\0{address or 'unknown'}\0{identity or ''}".encode("utf-8")
        return sha256(raw).hexdigest()

    def allow(self, scope, address=None, identity=None, now=None):
        now = monotonic() if now is None else float(now)
        key = self._key(scope, address, identity)
        with self._lock:
            entry = self._entries.get(key)
            if entry is None or now - entry[0] >= self.window_seconds:
                if len(self._entries) >= self.max_keys:
                    self._entries = {
                        k: v
                        for k, v in self._entries.items()
                        if now - v[0] < self.window_seconds
                    }
                    if len(self._entries) >= self.max_keys:
                        oldest = min(self._entries, key=lambda k: self._entries[k][0])
                        self._entries.pop(oldest, None)
                self._entries[key] = (now, 1)
                return True

            started, count = entry
            if count >= self.limit:
                return False

            self._entries[key] = (started, count + 1)
            return True

    def reset(self, scope, address=None, identity=None):
        key = self._key(scope, address, identity)
        with self._lock:
            self._entries.pop(key, None)


sensitive_limiter = FixedWindowLimiter(limit=5, window_seconds=900)


def validate_xlsx_upload(
    upload,
    max_bytes=5 * 1024 * 1024,
    max_uncompressed_bytes=20 * 1024 * 1024,
    max_entries=1000,
):
    """Validate an XLSX upload with compressed and expanded ZIP limits."""

    filename = getattr(upload, "filename", "") or ""

    if not filename.lower().endswith(".xlsx"):
        raise ValueError("Please upload a valid XLSX file.")

    if not hasattr(upload, "stream"):
        raise ValueError("Please upload a valid XLSX file.")

    if max_bytes <= 0 or max_uncompressed_bytes <= 0 or max_entries <= 0:
        raise ValueError("XLSX validation limits must be positive.")

    stream = upload.stream

    try:
        original_position = stream.tell()
    except (AttributeError, OSError):
        original_position = None

    try:
        stream.seek(0)
        data = stream.read(max_bytes + 1)

        if len(data) > max_bytes:
            raise ValueError("Upload exceeds the 5 MB size limit.")

        if not data:
            raise ValueError("Please upload a valid XLSX file.")

        try:
            with ZipFile(BytesIO(data), "r") as workbook:
                required_parts = {
                    "[Content_Types].xml",
                    "xl/workbook.xml",
                }

                if not required_parts.issubset(set(workbook.namelist())):
                    raise ValueError("Please upload a valid XLSX workbook.")

                entries = workbook.infolist()

                if len(entries) > max_entries:
                    raise ValueError("XLSX workbook contains too many ZIP entries.")

                total_uncompressed_size = sum(entry.file_size for entry in entries)

                if total_uncompressed_size > max_uncompressed_bytes:
                    raise ValueError(
                        "XLSX workbook exceeds the maximum uncompressed size."
                    )

                if workbook.testzip() is not None:
                    raise ValueError("Please upload a valid XLSX workbook.")

        except (BadZipFile, OSError):
            raise ValueError("Please upload a valid XLSX file.")

        return True

    finally:
        if original_position is not None:
            try:
                stream.seek(original_position)
            except (AttributeError, OSError):
                pass


def write_audit_log(
    cursor,
    actor_user_id,
    event_type,
    resource_type=None,
    resource_id=None,
    details=None,
):
    """Insert a privacy-conscious audit event using the caller's transaction.

    Callers should pass only non-sensitive metadata. Passwords, OTPs, face
    encodings, uploaded content, and raw request bodies must never be logged.
    The caller controls commit/rollback so the event can be atomic with its
    corresponding database change.
    """
    if not isinstance(event_type, str) or not event_type.strip():
        raise ValueError("event_type is required")
    payload = json.dumps(details or {}, ensure_ascii=False, separators=(",", ":"))
    cursor.execute(
        """INSERT INTO audit_logs
           (actor_user_id, event_type, resource_type, resource_id, details_json)
           VALUES (%s, %s, %s, %s, %s)""",
        (
            actor_user_id,
            event_type[:80],
            resource_type[:80] if resource_type else None,
            str(resource_id)[:100] if resource_id is not None else None,
            payload,
        ),
    )


@pytest.mark.parametrize(
    ("limit", "window_seconds", "max_keys"),
    [
        (0, 60, 100),
        (-1, 60, 100),
        (5, 0, 100),
        (5, -10, 100),
        (5, 60, 0),
        (5, 60, -1),
    ],
)
def test_limiter_rejects_invalid_configuration(limit, window_seconds, max_keys):
    with pytest.raises(ValueError):
        FixedWindowLimiter(
            limit=limit,
            window_seconds=window_seconds,
            max_keys=max_keys,
        )
