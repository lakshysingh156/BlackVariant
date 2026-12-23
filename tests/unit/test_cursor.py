import base64
import uuid
from datetime import UTC, datetime

import pytest

from blackvariant.api.cursor import InvalidCursorError, decode_cursor, encode_cursor


def test_roundtrip() -> None:
    created_at = datetime(2026, 12, 23, 12, 30, 15, 123456, tzinfo=UTC)
    row_id = uuid.uuid4()
    encoded = encode_cursor(created_at, row_id)
    decoded_at, decoded_id = decode_cursor(encoded)
    assert decoded_at == created_at
    assert decoded_id == row_id
    assert "=" not in encoded


@pytest.mark.parametrize(
    "cursor",
    [
        "",
        "!!!not-base64!!!",
        base64.urlsafe_b64encode(b"not json").decode(),
        base64.urlsafe_b64encode(b'{"c": 1, "i": "x"}').decode(),
        base64.urlsafe_b64encode(b'{"c": "not-a-date", "i": "x"}').decode(),
        base64.urlsafe_b64encode(b'{"i": "00000000-0000-0000-0000-000000000000"}').decode(),
    ],
)
def test_malformed_cursors_rejected(cursor: str) -> None:
    with pytest.raises(InvalidCursorError):
        decode_cursor(cursor)
