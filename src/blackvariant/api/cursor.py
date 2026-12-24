"""Opaque cursor helpers for keyset pagination on ``(created_at, id)``."""

import base64
import binascii
import json
import uuid
from datetime import datetime


class InvalidCursorError(Exception):
    pass


INVALID_CURSOR_DETAIL = "The pagination cursor is malformed."


def encode_cursor(created_at: datetime, row_id: uuid.UUID) -> str:
    payload = json.dumps({"c": created_at.isoformat(), "i": str(row_id)}, separators=(",", ":"))
    return base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii").rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
        data = json.loads(raw)
        created_at = datetime.fromisoformat(data["c"])
        row_id = uuid.UUID(data["i"])
    except (binascii.Error, ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise InvalidCursorError(INVALID_CURSOR_DETAIL) from exc
    return created_at, row_id
